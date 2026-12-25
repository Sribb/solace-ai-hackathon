"""Patient search in the hospital's own record system, over FHIR R4.

There are two ways in. A signed-in clinician's own connection (`conn`, from
services/ehr_live.py) is used whenever they have one. Without it, set EHR_FHIR_BASE_URL (and EHR_FHIR_ACCESS_TOKEN if it needs one) to turn it on. Until then
every lookup answers "nothing found" without leaving this server, so a patient's name is never
sent anywhere. To demo a match with made-up people, point EHR_FHIR_BASE_URL at the public
SMART Health IT sandbox, https://launch.smarthealthit.org/v/r4/fhir.

Operations:
  - Hard timeout: 6s for primary Patient search, 4s for each follow-on resource
  - Any error reads as "nothing found", so check-in carries on regardless
"""
from __future__ import annotations

import logging
import os
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from difflib import SequenceMatcher
from typing import Any

import httpx

from lib import ehr_directory
from services import ehr_live, ehr_people

log = logging.getLogger(__name__)

SEARCH_TIMEOUT_S = 6.0
RESOURCE_TIMEOUT_S = 4.0

# --- Identity matching configuration ----------------------------------------------
# Patient-safety critical: a wrong-chart match can pre-fill an intake with the
# wrong allergies / meds / problem list. The decision engine below is biased
# toward NOT matching when there is any doubt. A miss is a recoverable demo
# annoyance; a false match is a clinical incident.
#
# Weighted scoring: each signal contributes points toward a 0.0-1.0 confidence.
# A candidate must clear MATCH_THRESHOLD *and* survive the hard-reject gates
# (DOB conflict, ambiguous top-two) to be returned. Otherwise the caller gets
# None and falls through to the next lookup path.
NAME_WEIGHT = 0.40
DOB_WEIGHT = 0.35
SEX_WEIGHT = 0.10
PHONE_WEIGHT = 0.10
MRN_WEIGHT = 0.05

# Minimum confidence to auto-accept a single candidate.
MATCH_THRESHOLD = 0.72
# Below this a candidate is rejected outright (no_match).
NO_MATCH_CEILING = 0.50
# Fuzzy name-similarity floor — below this names are treated as different people.
NAME_SIMILARITY_FLOOR = 0.80
# If the best and second-best candidates are within this confidence gap, the
# result is ambiguous and we refuse to guess.
AMBIGUITY_MARGIN = 0.12


def _base_url() -> str:
    return os.environ.get("EHR_FHIR_BASE_URL", "").strip().rstrip("/")


def connected(conn: ehr_live.Connection | None = None) -> bool:
    """True once there is a record system to ask."""
    return conn is not None or bool(_base_url())


def _auth_header() -> dict[str, str]:
    """Token comes from the SMART backend-services flow when wired against
    Epic/Cerner. Public SMART Health IT sandbox needs no auth, so empty dict is fine."""
    tok = os.environ.get("EHR_FHIR_ACCESS_TOKEN", "").strip()
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _client() -> httpx.Client:
    headers = {"Accept": "application/fhir+json", **_auth_header()}
    return httpx.Client(timeout=SEARCH_TIMEOUT_S, headers=headers)


# ----------------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------------


def match_by_demographics(
    *,
    given: str,
    family: str,
    birth_date: str = "",
    gender: str = "",
    phone: str = "",
    conn: ehr_live.Connection | None = None,
) -> dict[str, Any] | None:
    """Search FHIR Patient by name + birthDate and run the identity decision
    engine over the candidates.

    Returns the normalized record (allergies, meds, conditions, prior visits
    already fetched) ONLY when the decision engine returns status == "matched".
    On "needs_review" or "no_match" — including the dangerous case where the
    only candidate's DOB conflicts with the supplied DOB — this returns None so
    the caller falls through to the next lookup path rather than writing to a
    wrong chart.

    `birth_date` should be YYYY-MM-DD when known.
    """
    given = (given or "").strip()
    family = (family or "").strip()
    if not given and not family:
        return None

    params: dict[str, str] = {"_count": "10"}
    if family:
        params["family"] = family
    if given:
        params["given"] = given
    if birth_date:
        params["birthdate"] = birth_date
    if gender:
        params["gender"] = gender.lower()

    bundle = _search("Patient", params) if conn is None else ehr_people.candidates(conn, family, given, birth_date)
    if not bundle:
        return None

    candidates = [
        (e.get("resource") or {})
        for e in (bundle.get("entry", []) or [])
        if (e.get("resource") or {}).get("resourceType") == "Patient"
    ]
    candidates = [c for c in candidates if c]
    if not candidates:
        return None

    query = {
        "given": given,
        "family": family,
        "birth_date": birth_date,
        "gender": gender,
        "phone": phone,
        "mrn": "",
    }
    decision = match_status(query, candidates)
    log.info(
        "FHIR demographic match: status=%s confidence=%.2f reason=%s",
        decision["status"], decision["confidence"], decision["reason"],
    )
    if decision["status"] != "matched" or decision["patient"] is None:
        return None

    return _enrich_patient(decision["patient"], conn)


def match_by_member_id(member_id: str, provider_hint: str = "") -> dict[str, Any] | None:
    """Search FHIR Patient by insurance identifier.

    Insurance member_id is shared across a family plan: a spouse and children
    can all carry the same subscriber id. If the search returns more than one
    distinct Patient we CANNOT tell which family member is at the desk from the
    member_id alone — returning entries[0] would be a coin-flip wrong-chart
    risk. In that case this hardens to None and the caller falls through to a
    name+DOB lookup, which can actually disambiguate.

    A single unambiguous hit is still a free win.
    """
    member_id = (member_id or "").strip()
    if not member_id:
        return None
    bundle = _search("Patient", {"identifier": member_id, "_count": "5"})
    if not bundle:
        return None

    resources = [
        (e.get("resource") or {})
        for e in (bundle.get("entry", []) or [])
        if (e.get("resource") or {}).get("resourceType") == "Patient"
    ]
    resources = [r for r in resources if r]
    if not resources:
        return None

    # Collapse duplicates of the same logical Patient (same id).
    distinct: dict[str, dict[str, Any]] = {}
    for r in resources:
        rid = str(r.get("id") or id(r))
        distinct.setdefault(rid, r)

    if len(distinct) > 1:
        log.info(
            "FHIR member_id %s resolved to %d distinct patients (family plan) "
            "- refusing to guess, returning None",
            _redact_id(member_id), len(distinct),
        )
        return None

    return _enrich_patient(next(iter(distinct.values())))


# ----------------------------------------------------------------------------------
# Identity decision engine
# ----------------------------------------------------------------------------------


def match_status(query: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Decide whether any FHIR Patient candidate is the person described by
    `query`. Patient-safety critical — biased toward refusing to match.

    `query` keys (all optional, strings): given, family, birth_date, gender,
    phone, mrn. `candidates` is a list of raw FHIR Patient resources.

    Returns a dict:
      {
        "status":     "matched" | "needs_review" | "no_match",
        "confidence": float 0.0-1.0,        # confidence of the top candidate
        "reason":     str,                   # human-readable explanation
        "patient":    dict | None,           # the chosen FHIR Patient, or None
      }

    Hard-reject gates (any one forces a non-"matched" status):
      - top score below MATCH_THRESHOLD
      - DOB conflict: query DOB present and differs from candidate DOB
      - ambiguous top-two: best and runner-up within AMBIGUITY_MARGIN
    """
    if not candidates:
        return _decision("no_match", 0.0, "no candidates returned by FHIR", None)

    scored = [(_score_candidate(query, c), c) for c in candidates]
    # Sort by confidence descending; on ties keep input order (stable sort).
    scored.sort(key=lambda sc: sc[0]["confidence"], reverse=True)

    best_score, best_patient = scored[0]
    confidence = best_score["confidence"]

    # Gate 1 — DOB conflict on the top candidate. A wrong DOB means a wrong
    # person, full stop. Never match across a DOB mismatch.
    if best_score["dob_conflict"]:
        return _decision(
            "no_match", confidence,
            "top candidate's date of birth conflicts with the supplied DOB",
            None,
        )

    # Gate 2 — name too dissimilar. Even a strong DOB hit is not enough if the
    # name is a different person (DOB collisions happen).
    if best_score["name_similarity"] < NAME_SIMILARITY_FLOOR:
        return _decision(
            "no_match", confidence,
            f"best candidate name similarity {best_score['name_similarity']:.2f} "
            f"below floor {NAME_SIMILARITY_FLOOR}",
            None,
        )

    # Gate 3 — sub-threshold score.
    if confidence < NO_MATCH_CEILING:
        return _decision(
            "no_match", confidence,
            f"top confidence {confidence:.2f} below no-match ceiling {NO_MATCH_CEILING}",
            None,
        )
    if confidence < MATCH_THRESHOLD:
        return _decision(
            "needs_review", confidence,
            f"top confidence {confidence:.2f} below match threshold {MATCH_THRESHOLD} "
            "- weak evidence, clinician must confirm",
            None,
        )

    # Gate 4 — ambiguous top-two. If a runner-up is nearly as good, we cannot
    # safely pick one. Demand a clear winner.
    if len(scored) > 1:
        runner_up = scored[1][0]["confidence"]
        if not scored[1][0]["dob_conflict"] and (confidence - runner_up) < AMBIGUITY_MARGIN:
            return _decision(
                "needs_review", confidence,
                f"top two candidates are too close (gap "
                f"{confidence - runner_up:.2f} < {AMBIGUITY_MARGIN}) "
                "- ambiguous, clinician must confirm",
                None,
            )

    return _decision(
        "matched", confidence,
        f"unique high-confidence match ({best_score['reason']})",
        best_patient,
    )


def _decision(status: str, confidence: float, reason: str, patient: dict | None) -> dict[str, Any]:
    return {
        "status": status,
        "confidence": round(float(confidence), 3),
        "reason": reason,
        "patient": patient,
    }


def _score_candidate(query: dict[str, Any], patient: dict[str, Any]) -> dict[str, Any]:
    """Weighted similarity score for one FHIR Patient against the query.

    Returns a dict with the overall `confidence` (sum of weighted signals,
    renormalized over the signals that were actually evaluable), the raw
    `name_similarity`, a `dob_conflict` boolean, and a `reason` summary.
    """
    signals: list[str] = []
    earned = 0.0
    possible = 0.0

    # --- Name (fuzzy, accent-folded) ---
    q_name = _norm_name(f"{query.get('given', '')} {query.get('family', '')}")
    c_name = _norm_name(_candidate_name(patient))
    name_sim = _name_similarity(q_name, c_name) if (q_name and c_name) else 0.0
    if q_name and c_name:
        possible += NAME_WEIGHT
        earned += NAME_WEIGHT * name_sim
        signals.append(f"name~{name_sim:.2f}")

    # --- DOB (exact match only; partial/mismatch flagged) ---
    q_dob = (query.get("birth_date") or "").strip()
    c_dob = (patient.get("birthDate") or "").strip()
    dob_conflict = False
    if q_dob and c_dob:
        possible += DOB_WEIGHT
        if q_dob == c_dob:
            earned += DOB_WEIGHT
            signals.append("dob=exact")
        elif len(q_dob) >= 4 and len(c_dob) >= 4 and q_dob[:4] == c_dob[:4]:
            # Same birth year, different month/day — still a conflict for a
            # full date, but note the partial agreement.
            dob_conflict = True
            signals.append("dob!=conflict(year-only)")
        else:
            dob_conflict = True
            signals.append("dob!=conflict")

    # --- Sex / gender ---
    q_sex = _normalize_sex(query.get("gender", ""))
    c_sex = _normalize_sex(patient.get("gender", ""))
    if q_sex and c_sex and q_sex not in {"other"} and c_sex not in {"other"}:
        possible += SEX_WEIGHT
        if q_sex == c_sex:
            earned += SEX_WEIGHT
            signals.append("sex=match")
        else:
            signals.append("sex!=mismatch")

    # --- Phone (digits-only comparison, tolerant of formatting/country code) ---
    q_phone = _digits(query.get("phone", ""))
    c_phone = _digits(_best_phone(patient))
    if q_phone and c_phone:
        possible += PHONE_WEIGHT
        if _phone_match(q_phone, c_phone):
            earned += PHONE_WEIGHT
            signals.append("phone=match")
        else:
            signals.append("phone!=mismatch")

    # --- MRN (exact identifier value) ---
    q_mrn = (query.get("mrn") or "").strip().lower()
    c_mrn = _find_mrn(patient.get("identifier") or []).strip().lower()
    if q_mrn and c_mrn:
        possible += MRN_WEIGHT
        if q_mrn == c_mrn:
            earned += MRN_WEIGHT
            signals.append("mrn=match")
        else:
            signals.append("mrn!=mismatch")

    # Renormalize over the signals we could actually evaluate, so a missing
    # phone number does not silently cap the confidence at 0.90.
    confidence = (earned / possible) if possible > 0 else 0.0

    return {
        "confidence": confidence,
        "name_similarity": name_sim,
        "dob_conflict": dob_conflict,
        "reason": ", ".join(signals) or "no comparable signals",
    }


# ----------------------------------------------------------------------------------
# Matching primitives
# ----------------------------------------------------------------------------------


def _fold_accents(s: str) -> str:
    """Strip diacritics so 'José' matches 'Jose'."""
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _norm_name(s: str) -> str:
    """Lowercase, accent-fold, drop punctuation, collapse whitespace."""
    s = _fold_accents(s or "").lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _name_similarity(a: str, b: str) -> float:
    """Fuzzy name similarity in [0, 1] via difflib.

    Compares the full normalized strings and also a token-set comparison so
    that word-order swaps ('Smith John' vs 'John Smith') and middle-name
    presence/absence do not tank the score. Returns the better of the two.
    """
    if not a or not b:
        return 0.0
    whole = SequenceMatcher(None, a, b).ratio()
    tok_a = " ".join(sorted(a.split()))
    tok_b = " ".join(sorted(b.split()))
    token = SequenceMatcher(None, tok_a, tok_b).ratio()
    return max(whole, token)


def _candidate_name(patient: dict[str, Any]) -> str:
    return _hn_to_string(_first_name(patient.get("name") or []))


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _phone_match(a: str, b: str) -> bool:
    """Phone equality tolerant of country codes — compare the last 10 digits."""
    if not a or not b:
        return False
    return a[-10:] == b[-10:] if (len(a) >= 10 and len(b) >= 10) else a == b


def _best_phone(patient: dict[str, Any]) -> str:
    """Prefer a mobile number, else any phone telecom."""
    telecoms = patient.get("telecom") or []
    for t in telecoms:
        if (t.get("system") or "").lower() == "phone" and (t.get("use") or "").lower() == "mobile":
            return str(t.get("value", ""))
    return _first_telecom(telecoms, "phone")


def _redact_id(value: str) -> str:
    """Mask an identifier for logs — never log a full member_id."""
    v = (value or "").strip()
    if len(v) <= 4:
        return "*" * len(v)
    return f"{'*' * (len(v) - 4)}{v[-4:]}"


# ----------------------------------------------------------------------------------
# Internal — Patient enrichment + FHIR fetch
# ----------------------------------------------------------------------------------


def linked_id(chart: dict[str, Any], conn: ehr_live.Connection | None = None) -> str:
    """The record a chart is linked to in *this* system. IDs repeat between systems, so a
    link made in one hospital's records would point at a stranger in another's."""
    made_in = chart.get("ehr_home") or ""
    here = ehr_directory.home(conn.url) if conn else _base_url()
    return str(chart.get("ehr_fhir_id") or "").strip() if made_in == here or (not made_in and not conn) else ""


def summary(patient: dict[str, Any]) -> dict[str, Any]:
    """Enough of a Patient to tell two people apart in a list."""
    dob = patient.get("birthDate") or ""
    return {
        "fhir_id": patient.get("id", ""), "name": _hn_to_string(_first_name(patient.get("name") or [])),
        "dob": dob, "age": _age_from_dob(dob), "sex": _normalize_sex(patient.get("gender") or ""),
        "mrn": _find_mrn(patient.get("identifier") or []), "phone": _best_phone(patient),
    }


def enrich(patient: dict[str, Any], conn: ehr_live.Connection | None = None) -> dict[str, Any]:
    return _enrich_patient(patient, conn)


def _enrich_patient(patient: dict[str, Any], conn: ehr_live.Connection | None = None) -> dict[str, Any]:
    """Given a FHIR Patient, fetch allergies + meds + problems + encounters in
    parallel and return the normalized Solace record shape.

    `missing` names whatever couldn't be read. An allergy list that failed to load and an
    empty one look the same otherwise, and only one of them is safe to act on."""
    patient_id = patient.get("id")
    if not patient_id:
        return {**_normalize_patient(patient, {}, {}, {}, {}), "missing": ["allergies", "medications", "conditions", "prior_visits"]}

    results = _chart_lists(patient_id, conn, _LISTS)
    record = _normalize_patient(
        patient,
        results.get("allergies", {}),
        results.get("medications", {}),
        results.get("conditions", {}),
        results.get("prior_visits", {}),
    )
    record["missing"] = [name for name in _LISTS if name not in results]
    # A long list comes in pages. Say when there is more than what we show.
    record["partial"] = [name for name, found in results.items() if name != "prior_visits" and _has_more(found)]
    return record


def for_prescribing(chart: dict[str, Any], conn: ehr_live.Connection | None) -> dict[str, Any] | None:
    """Allergies and medicines in the hospital record this chart is linked to, read right now and
    never stored. None when there is no link. `unread` names a list we can't vouch for."""
    if not str(chart.get("ehr_fhir_id") or "").strip():
        return None
    wanted = ("allergies", "medications")
    patient_id = linked_id(chart, conn)
    results: dict[str, dict] = {}
    if patient_id and (conn or connected()):
        try:
            results = _chart_lists(patient_id, conn, wanted)
        except ehr_live.RecordError:  # their sign-in ended. That can't stop someone prescribing.
            results = {}
    return {
        "allergies": _allergies(results.get("allergies", {})), "medications": _medications(results.get("medications", {})),
        "unread": [name for name in wanted if name not in results or _has_more(results[name])],
    }


_LISTS = ("allergies", "medications", "conditions", "prior_visits")


def _has_more(found: dict[str, Any]) -> bool:
    return any(link.get("relation") == "next" for link in found.get("link") or [])


def _chart_lists(patient_id: str, conn: ehr_live.Connection | None, wanted: tuple[str, ...]) -> dict[str, dict]:
    """The lists that loaded. One that failed is left out, so nobody mistakes it for an empty one."""
    fetches = {
        "allergies": ("AllergyIntolerance", {"patient": patient_id, "_count": "100"}),
        "medications": ("MedicationRequest", {"patient": patient_id, "status": "active", "_count": "100"}),
        "conditions": ("Condition", {"patient": patient_id, "clinical-status": "active", "_count": "100"}),
        "prior_visits": ("Encounter", {"patient": patient_id, "_count": "10", "_sort": "-date"}),
    }
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        future_to_key = {
            pool.submit(ehr_live.chart_list, conn, kind, patient_id) if conn else pool.submit(_search, kind, params): key
            for key, (kind, params) in fetches.items() if key in wanted
        }
        for fut in as_completed(future_to_key):
            key = future_to_key[fut]
            try:
                found = fut.result()
            except ehr_live.RecordError as e:
                if e.ended:
                    raise
                log.info("couldn't read %s: %s", key, e.status)
                found = None
            except Exception as e:  # noqa: BLE001
                log.info("FHIR enrich %s failed: %s", key, type(e).__name__)
                found = None
            if found is not None:
                results[key] = found
    return results


def _search(resource_type: str, params: dict[str, str]) -> dict[str, Any] | None:
    if not connected():
        return None
    url = f"{_base_url()}/{resource_type}"
    try:
        with _client() as c:
            resp = c.get(url, params=params, timeout=RESOURCE_TIMEOUT_S if resource_type != "Patient" else SEARCH_TIMEOUT_S)
            if resp.status_code != 200:
                log.info("FHIR %s -> %d", resource_type, resp.status_code)
                return None
            return resp.json()
    except httpx.TimeoutException:
        log.info("FHIR %s timed out", resource_type)
        return None
    except Exception as e:  # noqa: BLE001
        # Not the message: it quotes the address, and that holds a name and a birth date.
        log.info("FHIR %s error: %s", resource_type, type(e).__name__)
        return None


# ----------------------------------------------------------------------------------
# Normalization
# ----------------------------------------------------------------------------------


def _normalize_patient(
    patient: dict[str, Any],
    allergies_bundle: dict[str, Any],
    meds_bundle: dict[str, Any],
    conds_bundle: dict[str, Any],
    encounters_bundle: dict[str, Any],
) -> dict[str, Any]:
    """Reshape a FHIR Patient + related resources into Solace's EHR record shape.

    Solace's internal shape matches what the dashboard EHRPanel + intake prefill
    expect: a flat dict with allergies/medications/conditions/prior_visits arrays.
    """
    name = _hn_to_string(_first_name(patient.get("name") or []))
    dob = patient.get("birthDate") or ""
    gender = patient.get("gender") or ""
    mrn = _find_mrn(patient.get("identifier") or [])
    phone = _first_telecom(patient.get("telecom") or [], "phone")

    record = {
        "mrn": mrn or patient.get("id", ""),
        "fhir_id": patient.get("id", ""),
        "name": name,
        "dob": dob,
        "age": _age_from_dob(dob),
        "sex": _normalize_sex(gender),
        "phone": phone,
        "blood_type": "",
        "height_cm": None,
        "weight_kg": None,
        "bmi": None,
        "primary_care_provider": _pcp_from_general_practitioner(patient.get("generalPractitioner") or []),
        "insurance": "",
        "emergency_contact": _emergency_contact(patient.get("contact") or []),
        "allergies": _allergies(allergies_bundle),
        "medications": _medications(meds_bundle),
        "conditions": _conditions(conds_bundle),
        "family_history": [],
        "social_history": "",
        "immunizations": [],
        "prior_visits": _prior_visits(encounters_bundle),
        "source": "hospital_record",
    }
    return record


# ----------------------------------------------------------------------------------
# FHIR field helpers
# ----------------------------------------------------------------------------------


def _first_name(names: list[dict]) -> dict:
    if not names:
        return {}
    for n in names:
        if (n.get("use") or "").lower() == "official":
            return n
    return names[0]


def _hn_to_string(n: dict) -> str:
    if not isinstance(n, dict):
        return ""
    if n.get("text"):
        return str(n["text"])
    given = " ".join(n.get("given") or [])
    family = n.get("family") or ""
    parts = [p for p in (given, family) if p]
    return " ".join(parts).strip()


def _find_mrn(identifiers: list[dict]) -> str:
    for ident in identifiers:
        type_codings = ((ident.get("type") or {}).get("coding") or [])
        for c in type_codings:
            if c.get("code") in {"MR", "MRN"} or "medical record" in str(c.get("display", "")).lower():
                return str(ident.get("value", ""))
    return identifiers[0].get("value", "") if identifiers else ""


def _first_telecom(telecoms: list[dict], system: str) -> str:
    for t in telecoms:
        if (t.get("system") or "").lower() == system:
            return str(t.get("value", ""))
    return ""


def _pcp_from_general_practitioner(gps: list[dict]) -> str:
    if not gps:
        return ""
    return str(gps[0].get("display") or gps[0].get("reference") or "")


def _emergency_contact(contacts: list[dict]) -> str:
    for c in contacts:
        relationship = ((c.get("relationship") or [{}])[0].get("coding") or [{}])[0].get("display", "")
        name = _hn_to_string(c.get("name") or {})
        phone = _first_telecom(c.get("telecom") or [], "phone")
        if name:
            parts = [name]
            if relationship:
                parts.append(f"({relationship})")
            if phone:
                parts.append(phone)
            return " ".join(parts)
    return ""


def _age_from_dob(dob: str) -> int | None:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", dob)
    if not m:
        return None
    try:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        today = date.today()
        return today.year - y - ((today.month, today.day) < (mo, d))
    except Exception:  # noqa: BLE001
        return None


def _normalize_sex(g: str) -> str:
    g = (g or "").lower()
    if g in {"m", "male"}:
        return "male"
    if g in {"f", "female"}:
        return "female"
    return g or "other"


def _allergies(bundle: dict) -> list[str]:
    out: list[str] = []
    for e in bundle.get("entry", []) or []:
        r = e.get("resource") or {}
        if r.get("resourceType", "AllergyIntolerance") != "AllergyIntolerance" or _over(r):
            continue
        substance = (r.get("code") or {}).get("text") or _coding_display(r.get("code") or {})
        substance = re.sub(r" \((disorder|finding|substance|organism)\)$", "", substance)  # the code book's own label
        if not re.match(r"(none|nka|nkda|no known|no allerg|not on file)\b", substance.lower()):
            # One with no name still counts. Leaving it out would read as "no allergies".
            out.append(substance or "One with no name")
    return list(dict.fromkeys(out))


def _medications(bundle: dict) -> list[str]:
    out: list[str] = []
    for e in bundle.get("entry", []) or []:
        r = e.get("resource") or {}
        # Asked for the active ones, but a system that can't filter sends them all.
        if r.get("resourceType", "MedicationRequest") != "MedicationRequest" or r.get("status", "active") not in ("active", "on-hold"):
            continue
        med = (r.get("medicationCodeableConcept") or {}).get("text") or _coding_display(r.get("medicationCodeableConcept") or {})
        med = med or str((r.get("medicationReference") or {}).get("display") or "")  # how Epic names them
        if med:
            out.append(med)
    return out


def _conditions(bundle: dict) -> list[str]:
    out: list[str] = []
    for e in bundle.get("entry", []) or []:
        r = e.get("resource") or {}
        if r.get("resourceType", "Condition") != "Condition" or _over(r):
            continue
        cond = (r.get("code") or {}).get("text") or _coding_display(r.get("code") or {})
        cond = re.sub(r" \((disorder|finding|situation)\)$", "", cond)  # the code book's own label
        if cond and cond not in out:  # the same diagnosis is on the list once per visit in some systems
            out.append(cond)
    return out


def _prior_visits(bundle: dict) -> list[dict]:
    out: list[dict] = []
    for e in bundle.get("entry", []) or []:
        r = e.get("resource") or {}
        if r.get("status") in ("planned", "cancelled", "entered-in-error"):
            continue  # it hasn't happened, or never did
        period = r.get("period") or {}
        type_text = ""
        if r.get("type"):
            type_text = (r["type"][0] or {}).get("text") or _coding_display((r["type"][0] or {}))
        reason = ""
        rc = r.get("reasonCode") or []
        if rc:
            reason = rc[0].get("text") or _coding_display(rc[0])
        out.append({
            "date": (period.get("start") or "")[:10],
            "type": type_text or "Encounter",
            "facility": _ref_display(r.get("serviceProvider")),
            "chief_complaint": reason,
            "disposition": str(r.get("status") or ""),
            "note": "",
        })
    # Not every system can send the newest first.
    return sorted(out, key=lambda v: v["date"], reverse=True)[:10]


def _over(resource: dict) -> bool:
    """True for an allergy or condition marked resolved, inactive or entered by mistake."""
    def codes(field: str) -> set[str]:
        return {str(c.get("code")) for c in (resource.get(field) or {}).get("coding") or []}

    return bool(codes("clinicalStatus") & {"inactive", "resolved", "remission"}
                or codes("verificationStatus") & {"entered-in-error", "refuted"})


def _coding_display(field: dict) -> str:
    coding = (field.get("coding") or [])
    if coding:
        return str(coding[0].get("display") or coding[0].get("code") or "")
    return ""


def _ref_display(ref: dict | None) -> str:
    if not ref:
        return ""
    return str(ref.get("display") or ref.get("reference") or "")

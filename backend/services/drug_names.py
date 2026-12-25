"""Medicine and allergy names the way people write them, turned into the names the rules use.

A check-in form says "Sulfa" and "Blood thinners". A hospital record says "Amoxicillin 500 MG
Oral Capsule". A doctor types "ketorolac 15 mg IV". The safety rules know "sulfonamide",
"anticoagulant", "amoxicillin" and "ketorolac". A name that isn't turned into one of those is
never checked, and nothing on the screen says so.
"""
from __future__ import annotations

import re
from typing import Any

# --------------------------------------------------------------------------
# Brand -> generic canonical key
# --------------------------------------------------------------------------
ALIASES: dict[str, str] = {
    "advil": "ibuprofen", "motrin": "ibuprofen", "ibuprofen": "ibuprofen",
    "tylenol": "acetaminophen", "acetaminophen": "acetaminophen", "paracetamol": "acetaminophen",
    "aspirin": "aspirin", "asa": "aspirin", "bayer": "aspirin",
    "naproxen": "naproxen", "aleve": "naproxen",
    "ketorolac": "ketorolac", "toradol": "ketorolac",
    "celecoxib": "celecoxib", "celebrex": "celecoxib",
    "diclofenac": "diclofenac", "voltaren": "diclofenac",
    "meloxicam": "meloxicam", "mobic": "meloxicam",
    "indomethacin": "indomethacin", "indocin": "indomethacin",
    "warfarin": "warfarin", "coumadin": "warfarin",
    "eliquis": "apixaban", "apixaban": "apixaban",
    "xarelto": "rivaroxaban", "rivaroxaban": "rivaroxaban",
    "pradaxa": "dabigatran", "dabigatran": "dabigatran",
    "savaysa": "edoxaban", "edoxaban": "edoxaban",
    "enoxaparin": "enoxaparin", "lovenox": "enoxaparin",
    "heparin": "heparin",
    "clopidogrel": "clopidogrel", "plavix": "clopidogrel",
    "ticagrelor": "ticagrelor", "brilinta": "ticagrelor",
    "lipitor": "atorvastatin", "atorvastatin": "atorvastatin",
    "crestor": "rosuvastatin", "rosuvastatin": "rosuvastatin",
    "simvastatin": "simvastatin", "zocor": "simvastatin",
    "pravastatin": "pravastatin", "pravachol": "pravastatin",
    "lovastatin": "lovastatin", "mevacor": "lovastatin",
    "metformin": "metformin", "glucophage": "metformin",
    "glipizide": "glipizide", "glucotrol": "glipizide",
    "glyburide": "glyburide",
    "insulin": "insulin",
    "lisinopril": "lisinopril", "zestril": "lisinopril", "prinivil": "lisinopril",
    "enalapril": "enalapril", "vasotec": "enalapril",
    "ramipril": "ramipril", "altace": "ramipril",
    "benazepril": "benazepril", "lotensin": "benazepril",
    "losartan": "losartan", "cozaar": "losartan",
    "valsartan": "valsartan", "diovan": "valsartan",
    "olmesartan": "olmesartan", "benicar": "olmesartan",
    "irbesartan": "irbesartan", "avapro": "irbesartan",
    "metoprolol": "metoprolol", "lopressor": "metoprolol", "toprol": "metoprolol",
    "atenolol": "atenolol", "tenormin": "atenolol",
    "carvedilol": "carvedilol", "coreg": "carvedilol",
    "propranolol": "propranolol", "inderal": "propranolol",
    "amlodipine": "amlodipine", "norvasc": "amlodipine",
    "diltiazem": "diltiazem", "cardizem": "diltiazem",
    "verapamil": "verapamil", "calan": "verapamil",
    "hctz": "hydrochlorothiazide", "hydrochlorothiazide": "hydrochlorothiazide",
    "chlorthalidone": "chlorthalidone",
    "furosemide": "furosemide", "lasix": "furosemide",
    "bumetanide": "bumetanide", "bumex": "bumetanide",
    "spironolactone": "spironolactone", "aldactone": "spironolactone",
    "eplerenone": "eplerenone", "inspra": "eplerenone",
    "triamterene": "triamterene",
    "sertraline": "sertraline", "zoloft": "sertraline",
    "fluoxetine": "fluoxetine", "prozac": "fluoxetine",
    "citalopram": "citalopram", "celexa": "citalopram",
    "escitalopram": "escitalopram", "lexapro": "escitalopram",
    "paroxetine": "paroxetine", "paxil": "paroxetine",
    "venlafaxine": "venlafaxine", "effexor": "venlafaxine",
    "duloxetine": "duloxetine", "cymbalta": "duloxetine",
    "trazodone": "trazodone",
    "amitriptyline": "amitriptyline", "elavil": "amitriptyline",
    "nortriptyline": "nortriptyline", "pamelor": "nortriptyline",
    "tramadol": "tramadol", "ultram": "tramadol",
    "oxycodone": "oxycodone", "percocet": "oxycodone", "oxycontin": "oxycodone",
    "hydrocodone": "hydrocodone", "vicodin": "hydrocodone", "norco": "hydrocodone",
    "morphine": "morphine", "ms contin": "morphine",
    "hydromorphone": "hydromorphone", "dilaudid": "hydromorphone",
    "fentanyl": "fentanyl",
    "codeine": "codeine",
    "alprazolam": "alprazolam", "xanax": "alprazolam",
    "lorazepam": "lorazepam", "ativan": "lorazepam",
    "clonazepam": "clonazepam", "klonopin": "clonazepam",
    "diazepam": "diazepam", "valium": "diazepam",
    "temazepam": "temazepam", "restoril": "temazepam",
    "zolpidem": "zolpidem", "ambien": "zolpidem",
    "diphenhydramine": "diphenhydramine", "benadryl": "diphenhydramine",
    "ondansetron": "ondansetron", "zofran": "ondansetron",
    "azithromycin": "azithromycin", "z-pak": "azithromycin", "zithromax": "azithromycin",
    "clarithromycin": "clarithromycin", "biaxin": "clarithromycin",
    "erythromycin": "erythromycin",
    "ciprofloxacin": "ciprofloxacin", "cipro": "ciprofloxacin",
    "levofloxacin": "levofloxacin", "levaquin": "levofloxacin",
    "moxifloxacin": "moxifloxacin", "avelox": "moxifloxacin",
    "amoxicillin": "amoxicillin", "amox": "amoxicillin",
    "ampicillin": "ampicillin", "unasyn": "ampicillin", "zosyn": "piperacillin",
    "augmentin": "amoxicillin-clavulanate", "amoxicillin-clavulanate": "amoxicillin-clavulanate",
    "penicillin": "penicillin", "pcn": "penicillin",
    "cephalexin": "cephalexin", "keflex": "cephalexin",
    "cefazolin": "cefazolin", "ancef": "cefazolin",
    "ceftriaxone": "ceftriaxone", "rocephin": "ceftriaxone",
    "cefuroxime": "cefuroxime", "ceftin": "cefuroxime",
    "cefdinir": "cefdinir", "omnicef": "cefdinir",
    "meropenem": "meropenem", "imipenem": "imipenem", "ertapenem": "ertapenem",
    "sulfamethoxazole": "sulfamethoxazole", "bactrim": "sulfamethoxazole-trimethoprim",
    "sulfamethoxazole-trimethoprim": "sulfamethoxazole-trimethoprim", "septra": "sulfamethoxazole-trimethoprim",
    "amiodarone": "amiodarone",
    "sotalol": "sotalol",
    "digoxin": "digoxin", "lanoxin": "digoxin",
    "potassium": "potassium chloride", "kcl": "potassium chloride",
    "sildenafil": "sildenafil", "viagra": "sildenafil",
    "tadalafil": "tadalafil", "cialis": "tadalafil",
    "vardenafil": "vardenafil", "levitra": "vardenafil",
    "nitroglycerin": "nitroglycerin", "ntg": "nitroglycerin",
    "isosorbide": "isosorbide", "imdur": "isosorbide",
    "gabapentin": "gabapentin", "neurontin": "gabapentin",
    "pregabalin": "pregabalin", "lyrica": "pregabalin",
    "ketoconazole": "ketoconazole",
    "fluconazole": "fluconazole", "diflucan": "fluconazole",
    "vancomycin": "vancomycin",
    "lithium": "lithium",
    "methotrexate": "methotrexate",
    "prednisone": "prednisone",
    "allopurinol": "allopurinol",
}


# --------------------------------------------------------------------------
# Therapeutic class map: canonical drug -> set of class tokens it belongs to.
# Interaction rules may reference a class token, so one rule covers the class.
# --------------------------------------------------------------------------
CLASSES: dict[str, set[str]] = {
    # NSAIDs
    "ibuprofen": {"nsaid"},
    "naproxen": {"nsaid"},
    "ketorolac": {"nsaid"},
    "celecoxib": {"nsaid"},
    "diclofenac": {"nsaid"},
    "meloxicam": {"nsaid"},
    "indomethacin": {"nsaid"},
    "aspirin": {"nsaid", "antiplatelet"},
    # SSRI / SNRI -> serotonergic
    "sertraline": {"ssri", "serotonergic"},
    "fluoxetine": {"ssri", "serotonergic"},
    "citalopram": {"ssri", "serotonergic", "qt_prolonging"},
    "escitalopram": {"ssri", "serotonergic", "qt_prolonging"},
    "paroxetine": {"ssri", "serotonergic"},
    "venlafaxine": {"snri", "serotonergic"},
    "duloxetine": {"snri", "serotonergic"},
    "trazodone": {"serotonergic"},
    "amitriptyline": {"tca", "serotonergic", "qt_prolonging"},
    "nortriptyline": {"tca", "qt_prolonging"},
    # Opioids -> CNS depressants; tramadol is also serotonergic
    "tramadol": {"opioid", "serotonergic", "cns_depressant"},
    "oxycodone": {"opioid", "cns_depressant"},
    "hydrocodone": {"opioid", "cns_depressant"},
    "morphine": {"opioid", "cns_depressant"},
    "hydromorphone": {"opioid", "cns_depressant"},
    "fentanyl": {"opioid", "cns_depressant"},
    "codeine": {"opioid", "cns_depressant"},
    # Benzodiazepines + Z-drugs -> CNS depressants
    "alprazolam": {"benzodiazepine", "cns_depressant"},
    "lorazepam": {"benzodiazepine", "cns_depressant"},
    "clonazepam": {"benzodiazepine", "cns_depressant"},
    "diazepam": {"benzodiazepine", "cns_depressant"},
    "temazepam": {"benzodiazepine", "cns_depressant"},
    "zolpidem": {"z_drug", "cns_depressant"},
    "diphenhydramine": {"anticholinergic", "cns_depressant"},
    # Anticoagulants / antiplatelets
    "warfarin": {"anticoagulant"},
    "apixaban": {"anticoagulant", "doac"},
    "rivaroxaban": {"anticoagulant", "doac"},
    "dabigatran": {"anticoagulant", "doac"},
    "edoxaban": {"anticoagulant", "doac"},
    "enoxaparin": {"anticoagulant"},
    "heparin": {"anticoagulant"},
    "clopidogrel": {"antiplatelet"},
    "ticagrelor": {"antiplatelet"},
    # Statins
    "atorvastatin": {"statin"},
    "rosuvastatin": {"statin"},
    "simvastatin": {"statin", "cyp3a4_statin"},
    "lovastatin": {"statin", "cyp3a4_statin"},
    "pravastatin": {"statin"},
    # RAAS + potassium-sparing -> hyperkalemia cluster
    "lisinopril": {"acei", "raas"},
    "enalapril": {"acei", "raas"},
    "ramipril": {"acei", "raas"},
    "benazepril": {"acei", "raas"},
    "losartan": {"arb", "raas"},
    "valsartan": {"arb", "raas"},
    "olmesartan": {"arb", "raas"},
    "irbesartan": {"arb", "raas"},
    "spironolactone": {"k_sparing_diuretic"},
    "eplerenone": {"k_sparing_diuretic"},
    "triamterene": {"k_sparing_diuretic"},
    "potassium chloride": {"potassium_supplement"},
    # Beta-blockers
    "metoprolol": {"beta_blocker"},
    "atenolol": {"beta_blocker"},
    "carvedilol": {"beta_blocker"},
    "propranolol": {"beta_blocker"},
    # Non-dihydropyridine CCBs (rate-controlling)
    "diltiazem": {"nondhp_ccb", "cyp3a4_inhibitor"},
    "verapamil": {"nondhp_ccb", "cyp3a4_inhibitor"},
    # Diuretics that cause hypokalemia
    "furosemide": {"loop_diuretic", "hypokalemic_diuretic"},
    "bumetanide": {"loop_diuretic", "hypokalemic_diuretic"},
    "hydrochlorothiazide": {"thiazide_diuretic", "hypokalemic_diuretic"},
    "chlorthalidone": {"thiazide_diuretic", "hypokalemic_diuretic"},
    # Macrolides + azoles -> CYP3A4 inhibitors; macrolides + FQs QT-prolonging
    "azithromycin": {"macrolide", "qt_prolonging"},
    "clarithromycin": {"macrolide", "cyp3a4_inhibitor", "qt_prolonging"},
    "erythromycin": {"macrolide", "cyp3a4_inhibitor", "qt_prolonging"},
    "ketoconazole": {"azole_antifungal", "cyp3a4_inhibitor"},
    "fluconazole": {"azole_antifungal", "cyp3a4_inhibitor"},
    "ciprofloxacin": {"fluoroquinolone", "qt_prolonging"},
    "levofloxacin": {"fluoroquinolone", "qt_prolonging"},
    "moxifloxacin": {"fluoroquinolone", "qt_prolonging"},
    # Antiarrhythmics
    "amiodarone": {"antiarrhythmic", "qt_prolonging", "cyp3a4_inhibitor"},
    "sotalol": {"antiarrhythmic", "qt_prolonging"},
    # Antiemetics
    "ondansetron": {"qt_prolonging"},
    # Nitrates / PDE5
    "nitroglycerin": {"nitrate"},
    "isosorbide": {"nitrate"},
    "sildenafil": {"pde5_inhibitor"},
    "tadalafil": {"pde5_inhibitor"},
    "vardenafil": {"pde5_inhibitor"},
    # Beta-lactams (for allergy cross-reactivity)
    "penicillin": {"penicillin", "beta_lactam"},
    "amoxicillin": {"penicillin", "beta_lactam"},
    "ampicillin": {"penicillin", "beta_lactam"},
    "amoxicillin-clavulanate": {"penicillin", "beta_lactam"},
    "cephalexin": {"cephalosporin", "beta_lactam"},
    "cefazolin": {"cephalosporin", "beta_lactam"},
    "ceftriaxone": {"cephalosporin", "beta_lactam"},
    "cefuroxime": {"cephalosporin", "beta_lactam"},
    "cefdinir": {"cephalosporin", "beta_lactam"},
    "meropenem": {"carbapenem", "beta_lactam"},
    "imipenem": {"carbapenem", "beta_lactam"},
    "ertapenem": {"carbapenem", "beta_lactam"},
    "sulfamethoxazole": {"sulfonamide"},
    "sulfamethoxazole-trimethoprim": {"sulfonamide"},
    # Misc
    "digoxin": {"cardiac_glycoside"},
    # A whole kind of medicine, when nobody named which one ("SSRIs" on the check-in form)
    "anticoagulant": {"unnamed_anticoagulant"},
    "ssri": {"serotonergic"},
    "opioid": {"cns_depressant"},
    "benzodiazepine": {"cns_depressant"},
    "acei": {"raas"},
    "arb": {"raas"},
}


# A kind of medicine rather than one of them.
_KINDS: tuple[tuple[str, str], ...] = (
    (r"sul(?:f|ph)a(?: (?:drugs?|antibiotics?|meds?))?|sul(?:f|ph)onamides?", "sulfonamide"),
    (r"nsaids?|(?:non-?steroidal )?anti-?inflammator(?:y|ies)", "nsaid"),
    (r"penicillins", "penicillin"), (r"cephalosporins?", "cephalosporin"), (r"carbapenems?", "carbapenem"),
    (r"beta-?lactams?", "beta_lactam"), (r"macrolides?", "macrolide"), (r"(?:fluoro)?quinolones?", "fluoroquinolone"),
    (r"blood thinners?|anti-?coagulants?", "anticoagulant"), (r"anti-?platelets?", "antiplatelet"),
    (r"ssris?", "ssri"), (r"snris?", "snri"), (r"opioids?|opiates?|narcotics?", "opioid"),
    (r"benzodiazepines?|benzos?", "benzodiazepine"), (r"statins?", "statin"),
    (r"ace[- ]inhibitors?", "acei"), (r"beta[- ]?blockers?", "beta_blocker"), (r"nitrates?", "nitrate"),
)
# Longest first, so "amoxicillin-clavulanate" is read whole.
_KNOWN = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(n) for n in sorted(ALIASES, key=len, reverse=True)) + r")(?![\w]|-free)")
_POTASSIUM = re.compile(r"^potassium|\bpotassium (?:chloride|citrate|bicarbonate|gluconate|phosphate)")
# Drug families share a word ending by international rule, so one we never listed is still caught.
_STEMS: tuple[tuple[str, set[str]], ...] = (
    (r"[a-z]+cillin", {"penicillin", "beta_lactam"}), (r"(?:cef|ceph)[a-z]+", {"cephalosporin", "beta_lactam"}),
    (r"[a-z]+penem", {"carbapenem", "beta_lactam"}), (r"[a-z]+oxacin", {"fluoroquinolone"}),
    (r"[a-z]{3,}pril", {"acei", "raas"}), (r"[a-z]+sartan", {"arb", "raas"}), (r"[a-z]+olol", {"beta_blocker"}),
)
_STEM = re.compile(r"(?<![\w-])(?:" + "|".join(pattern for pattern, _ in _STEMS) + r")(?!\w|-free)")
_KIND = [(re.compile(rf"(?<![\w-])(?:{words})(?![\w]|-free)"), token) for words, token in _KINDS]


# How a medicine comes, which is no part of its name: "levetiracetam 500 mg oral tablet".
_FORM = re.compile(r"\b(?:oral|tablets?|capsules?|injection|solution|suspension|iv|im|po|er|xr|sr|substance|allergy)\b")


def _bare(text: str) -> str:
    """The name alone, for a medicine we have no rule for. It still has to match itself."""
    return " ".join(_FORM.sub(" ", re.split(r"\s+\d|\s*\(|,", text)[0]).split()) or text


def _named(text: str) -> list[str]:
    found = [m.group() for m in _KNOWN.finditer(text)]
    # "Losartan potassium" is losartan. The potassium is the salt it comes as.
    known = [ALIASES[n] for n in found if n != "potassium" or _POTASSIUM.search(text)]
    kinds = {token for _, token in _KIND}
    return known + [n for n in _STEM.findall(text) if n not in ALIASES and n not in kinds]


def classes(drug: str) -> set[str]:
    """Every word a rule could know this medicine by: its own name and each family it is in."""
    by_ending = next((family for pattern, family in _STEMS if re.fullmatch(pattern, drug)), set())
    return {drug} | (CLASSES.get(drug) or by_ending)


def _kinds(text: str) -> list[str]:
    return [token for pattern, token in _KIND if pattern.search(text)]


def medicines(text: str) -> list[str]:
    """Every medicine in one entry. A kind counts only when no medicine is named, so
    "Blood thinners (Warfarin)" is warfarin and isn't counted twice."""
    text = " ".join((text or "").lower().split())
    if text in ALIASES:
        return [ALIASES[text]]
    return list(dict.fromkeys(_named(text) or _kinds(text) or ([_bare(text)] if text else [])))


def allergens(text: str) -> list[str]:
    """Everything one allergy entry names, medicines and kinds alike."""
    text = " ".join((text or "").lower().split())
    return list(dict.fromkeys(_named(text) + _kinds(text) or ([_bare(text)] if text else [])))


def taking(info: dict[str, Any] | None) -> list[str]:
    """What the patient says they take. The form asks which blood thinner in a separate box, so
    that answer stands in for "Blood thinners". "Other" doesn't say which, so it stays general."""
    info = info or {}
    which = str(info.get("blood_thinner_name") or "").strip()
    named = which and which.lower() != "other"
    meds = info.get("medications") or info.get("meds") or []
    meds = meds.replace("\n", ",").split(",") if isinstance(meds, str) else meds
    listed = [t for m in meds if (t := str(m or "").strip())]
    out = [which if named and t.lower() == "blood thinners" else t for t in listed]
    return out + [which] if named and which not in out else out

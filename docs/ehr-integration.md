# EHR integration (SMART on FHIR)

A clinician signs in on their hospital's own page. Solace then reads and adds to records as that
person, with whatever that hospital lets them do.

| What | Where |
|---|---|
| The record systems, and the setting names | `backend/lib/ehr_vendors.py` |
| How each system likes to be asked, and what it lets us add | `backend/lib/ehr_connectors.py` |
| Notes and diagnoses in each system's own form | `backend/services/ehr_shapes.py` |
| How to get each vendor's approval, and what to put on its form | `backend/lib/ehr_approvals.py` |
| 133,000 hospitals and clinics with their addresses | `backend/lib/ehr_directory.py`, rebuilt by `scripts/build_ehr_directory.py` |
| Sign-in, coming back, linking to a Solace clinician | `backend/services/ehr_signin.py`, `backend/routers/ehr_auth.py` |
| Reading, adding, renewing the sign-in | `backend/services/ehr_live.py` |
| Where the hospital's keys are kept | `backend/lib/ehr_store.py` |
| Screens | `frontend/src/pages/ConnectHospital.tsx`, `EHRCallback.tsx`, `EHROpen.tsx`, `frontend/src/components/ehr/` |

## What works out of the box

The practice hospital (SMART Health IT's public test system) needs no registration. Every other
system turns away apps it hasn't approved, so each needs a client ID first. Until then Solace says
so on the hospital's page instead of sending people to an error.

## Turning a record system on

1. In Solace, open Clinical tools > Record system > "For your IT team". It lists every system,
   where to register, and the addresses to paste in.
2. Register Solace as an app for clinicians. `docs/epic-sandbox-setup.md` has Epic's form field by field.
3. Set what the vendor gives you on the server, then redeploy:

| Setting | For |
|---|---|
| `SOLACE_<VENDOR>_CLIENT_ID` | Real hospitals |
| `SOLACE_<VENDOR>_TEST_CLIENT_ID` | The vendor's own test system |
| `SOLACE_<VENDOR>_TEST_CLIENT_SECRET` | The secret for that test system, if it gave one |
| `SOLACE_<VENDOR>_CLIENT_SECRET` | If the vendor issued a secret |
| `SOLACE_<VENDOR>_PRIVATE_KEY`, `SOLACE_<VENDOR>_KID` | If the vendor uses a signing key |
| `SOLACE_API_BASE_URL` | This server's public address, if it isn't on Vercel or the original AWS address |

The old `SOLACE_CERNER_...` names still work for Oracle Health. Real hospitals also have to turn
Solace on themselves. That part is per hospital, not per vendor.

The public demo (`SOLACE_MODE=hosted`) only connects to test systems, whatever is set.

## How sign-in runs

1. The browser makes a secret and sends only its fingerprint to `POST /api/auth/ehr/start`, with the hospital.
2. The server reads that hospital's sign-in address from its own server, and sends back where to go.
3. The clinician signs in there. The hospital returns them to `GET /api/auth/ehr/callback`, which
   passes a one-time code to the browser. No hospital keys ever reach the browser.
4. The browser trades the code and its secret at `POST /api/auth/ehr/exchange`.
5. The first time, the clinician also signs in to Solace, and `POST /api/auth/ehr/claim` ties the two
   accounts together. A hospital login alone never makes someone a Solace clinician.

Opened from a button inside the record system, the same steps start at `/<workspace>/ehr/open`.

## Known limits

- Only the practice hospital has been tested end to end. The others' servers were checked for what
  they allow, but signing in to them needs their client IDs.
- NextGen Enterprise publishes no sign-in address for clinicians. Only NextGen Office is listed.
- Some systems let clinicians look but not add. Solace says which on the connection card.
- Touching real patients also needs each vendor's security review and each hospital's agreement.

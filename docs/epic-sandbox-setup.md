# Epic on FHIR — sandbox app registration

A 30-minute self-service signup at <https://fhir.epic.com/Developer/Apps> wires real Epic SMART-on-FHIR sign-in into Solace. Free, no contract, immediate access to Epic's R4 sandbox with synthetic test patients.

Below is the exact form data Epic asks for. Open this doc + the Epic developer portal side by side and copy-paste each field.

## Prerequisites

- Personal email (any domain). Epic creates one free developer account per email.
- 30 minutes.
- The addresses under Clinical tools > Record system > "For your IT team" on the Solace you are setting up. They change with the server, so copy them from there.

## Steps

### 1. Create an Epic on FHIR account

1. Go to <https://fhir.epic.com/>
2. Click **Sign up** in the top-right
3. Verify email
4. Sign in to the developer portal

### 2. Create a new app

1. Click **Apps** → **Create**
2. Choose **R4** (FHIR version)

### 3. Fill the app form

| Field | Value |
|---|---|
| **Application Name** | `Solace Triage (Sandbox)` |
| **Application Audience** | `Clinicians or Administrative Users` |
| **Application Type** | `Confidential Client` (public client also works; confidential is more flexible) |
| **Incoming API Endpoints** | Read and search for Patient, AllergyIntolerance, MedicationRequest, Condition and Encounter. Read for Practitioner. Create for DocumentReference (Clinical Notes) and Condition. Epic has no way for an outside app to add a triage level, so it goes in the check-in note. |
| **SMART on FHIR Version** | `R4`, with SMART scope version `v2` and 64-character FHIR IDs |
| **Redirect URI** | The "Redirect address" from Solace. On the public demo: `https://solace-ai-api.vercel.app/api/auth/ehr/callback` |
| **Backend OAuth client?** | No. A clinician always signs in. |
| **Description** | `AI-powered ER triage with patient intake, ambient scribe, and EHR auto-population. Reads Patient, AllergyIntolerance, MedicationRequest, Condition, Encounter, and Practitioner; writes DocumentReference and Condition.` |

### 4. Select FHIR scopes

Solace asks for these each time someone signs in (`scopes` in `backend/services/ehr_signin.py`), as `.rs` and `.c` or as `.read` and `.write`, whichever the hospital's server speaks.

- Read: `user/Patient`, `user/AllergyIntolerance`, `user/MedicationRequest`, `user/Condition`, `user/Encounter`, `user/Practitioner`
- Add: `user/DocumentReference`, `user/Condition`
- Sign-in: `openid`, `fhirUser`, `profile`, and `launch` when opened from inside a chart

### 5. Save and capture the client ID

Epic generates a `Non-Production Client ID` (a UUID). **Copy it.** This is `SOLACE_EPIC_TEST_CLIENT_ID` in Solace. It only works on Epic's own test system.

The `Production Client ID` is `SOLACE_EPIC_CLIENT_ID`. It works at a hospital once that hospital has turned Solace on.

If you chose a confidential client, put its secret in `SOLACE_EPIC_CLIENT_SECRET`.

### 6. Give the server the client ID

On Vercel, add `SOLACE_EPIC_TEST_CLIENT_ID` to the API project's environment variables and redeploy. On AWS:

```bash
aws lambda update-function-configuration \
  --function-name solace-api \
  --region us-east-1 \
  --environment "Variables={\
    SOLACE_MODE=aws,\
    HEALTHSCRIBE_ROLE_ARN=arn:aws:iam::704229156617:role/solace-healthscribe-data-access,\
    SOLACE_EPIC_TEST_CLIENT_ID=<paste-the-client-id-here>\
  }"
```

(Keep the existing env vars in the same update — Lambda replaces the whole env block on each call.)

### 7. Test the live flow

1. Open the clinician sign-in page and choose **Sign in with your hospital**
2. Choose **Epic**, then Epic's test system
3. Epic's own login page opens. Use the clinician login from Epic's test data page, <https://fhir.epic.com/Documentation?docId=testpatients>. The `fhircamila` and `fhirderrick` logins are patients, so they won't work here.
4. The first time, sign in to Solace as well, so it knows which clinician that Epic login belongs to

### 8. Confirm a real Patient.read

Clinical tools > Record system > "Find someone" searches Epic's test patients. Open one, link them to a chart, and their allergies, medicines and visits show on that chart.

## What this unlocks

- Real Epic SMART-on-FHIR sign-in (the PIN still works too)
- Real Patient demographics, allergies, meds, conditions, encounters from Epic's sandbox
- Real `DocumentReference` write-back from a chart's Hospital record tab. Not yet tried against Epic itself

## Every other record system

"For your IT team" in Solace lists all 18, with where to register and which setting each client ID goes in. The redirect address is the same for all of them.

## Production path (later, not for the sandbox demo)

Production requires:
1. App Orchard listing application (Epic, free, ~2 weeks)
2. SOC 2 Type II attestation (~6 months + ~$30K)
3. Customer-specific Epic instance registration per hospital

The sandbox flow above gets us through investor demos and pilot conversations. Production listing is a quarter-long project that starts after pilot signal.

# HIPAA checklist

What has to be true before Solace holds one real patient's record. Checked against the code and the rules on December 24, 2026. This is a working list, not legal advice.

**Short answer:** most of the code is ready. The paperwork, the Amazon account and the outside checks haven't started, and those are what a hospital will ask for first.

"Solace" here means Srideepya LLC, doing business as Solace. Under HIPAA it is a business associate: a company that handles records for a hospital.

## 1. Before the first real patient

Only a person can do these. Do them in this order.

- [ ] **Ask a health lawyer two questions.** Does the FDA count the priority score as a medical device? What must Texas patients be told about AI? Either answer could change the product.
- [ ] **Name a security officer and a privacy officer.** One adult can be both. `164.308(a)(2)`
- [ ] **Sign Amazon's health-data agreement** in the AWS account (AWS Artifact). `164.308(b)`
- [ ] **Sign one with Twilio** before any real call or text, and with Vercel if it will serve a clinic's app. Vercel offers it on Pro and Enterprise plans.
- [ ] **Write the risk analysis.** List where records live, what could go wrong, how likely and how bad, and what you'll do. HIPAA requires it, and it's the first thing investigators ask for. `164.308(a)(1)`
- [ ] **Write the policies** and keep each version for six years: who gets access, what happens when someone breaks a rule, lost laptops, backups, breaches, getting rid of data. `164.316`
- [ ] **Write the breach plan** with names and phone numbers. Section 5 has the deadlines. `164.308(a)(6)`
- [ ] **Train everyone** who can reach records and keep signed proof. Texas gives 90 days from hiring. `164.308(a)(5)`
- [ ] **Get cyber insurance.** Some record companies require it.
- [ ] **Pay an outside company to test the security**, and fix what they find.
- [ ] **Sign an agreement with the hospital itself.** No records before this. `164.504(e)`

## 2. Setting up a clinic

The server refuses to start, or refuses the feature, when most of these are missing.

- [ ] A separate AWS account for Solace, with a login code required for every person, in a US region. Texas requires records to stay in the US.
- [ ] Run, in order: `setup_security.py`, `setup_aws.py`, `setup_clinician_auth.py`, `setup_abuse_prevention.py`, `setup_waf_cloudfront.py`, `setup_security_alerts.py`, `setup_cloudwatch_alarms.py`, `enforce_ledger_immutability.py`
- [ ] Turn on Claude in Amazon Bedrock for that account
- [ ] `APP_BASE_URL`: the clinic's own Solace address. Nothing else is trusted.
- [ ] `SOLACE_API_BASE_URL`: the server's address, which hospital sign-in returns to
- [ ] Check that `setup_clinician_auth.py` made `AUDIT_SEAL_KEY` and `SECRET_BOX_KEY` in the `solace/clinician-auth` secret. Never run it with `--demo` for a clinic. To change `SECRET_BOX_KEY` later, keep the old value as `SECRET_BOX_KEY_OLD`
- [ ] `S3_BUCKET_MEDIA`: the private storage that `setup_aws.py` made
- [ ] `TWILIO_AUTH_TOKEN` and `SOLACE_PHONE_NUMBERS`, if the clinic uses calls or texts
- [ ] An email address on mysolaceclinic.com, verified with Amazon, so sign-in emails send
- [ ] `config.json` with `publicDemo` set to `false`
- [ ] Every staff member connects an authenticator app at first sign-in
- [ ] Restore a backup once, time it, and write down what happened

## 3. What the code already does

| HIPAA asks for | Solace |
|---|---|
| Each person has their own sign-in `164.312(a)` | Done. Codes from an authenticator app are required for clinic staff |
| Sessions end by themselves `164.312(a)` | Done. 15 quiet minutes, 30 minutes at most |
| People see only what their job needs `164.308(a)(4)` | Done. Roles are checked on the server, and hospitals are kept apart twice |
| Access ends when someone leaves `164.308(a)(3)` | Done. Removing a teammate signs them out right away |
| Records are locked when stored `164.312(a)` | Built. Works once section 2 is done |
| Records are locked when sent `164.312(e)` | Done |
| A log of who did what `164.312(b)` | Done. Changes to the log show, and the long-term copy is locked for six years |
| Proof that records weren't altered `164.312(c)` | Built for the visit record and the log |
| Wrong sign-in tries are watched `164.308(a)(5)` | Done. Five tries, then a 30-minute lock |
| Backups `164.308(a)(7)` | Built. Nobody has practiced a restore |
| Patients agree before AI is used `164.508` | Done. The text names the company that gets the data |
| Only the needed details go to AI `164.502(b)` | Done for details with a known pattern. A name spoken in a sentence can still get through |

## 4. What still needs building

- [ ] **A patient's copy of their record.** HIPAA and Texas both give patients this right. Until it's built, someone has to do it by hand. `164.524`
- [ ] **Deleting a patient's record on request**
- [ ] **A screen for reading the log.** Someone should look every week, and today that takes a developer. `164.308(a)(1)`
- [ ] **A way in during an emergency**, such as the sign-in service being down. `164.312(a)`
- [ ] **AI accuracy on real cases.** Every number so far comes from made-up patients

## 5. If records leak

The clock starts the day anyone at Solace finds out, or should have.

| Tell | By | Rule |
|---|---|---|
| Hospitals connected through eClinicalWorks or Veradigm: that company | 24 hours (eClinicalWorks), 1 business day (Veradigm) | Their developer terms |
| The hospital | As fast as possible, 60 days at the very most. Its agreement will usually say days | 45 CFR 164.410 |
| Texas attorney general, if 250 or more Texans are affected | 30 days | Bus. & Com. Code 521.053 |
| The people affected | 60 days. The hospital usually does this | 45 CFR 164.404, 521.053 |

## 6. Texas rules on top of HIPAA

- [ ] Records stay inside the US (SB 1188, since January 1, 2026)
- [ ] A clinician who uses AI in a diagnosis tells the patient and checks what the AI wrote (SB 1188, since September 1, 2025). Fines run from $5,000 to $250,000
- [ ] Training within 90 days of hiring, with signed proof (HB 300 and SB 1609)
- [ ] A written request for an electronic record is answered within 15 business days (HB 300)

## 7. Keep doing

- [ ] **Every push:** automatic tests, package checks and password scans (written, not switched on yet: pushing it needs a GitHub login with the workflow permission)
- [ ] **Every week:** read the log and any alarms
- [ ] **Every three months:** check who still has access
- [ ] **Every year:** redo the risk analysis, training, a backup restore and the outside test
- [ ] **Watch the new HIPAA security rule.** It was proposed January 6, 2025 and isn't final. July 2027 is the reported target. It would require login codes, encryption, yearly tests and a 72-hour recovery plan, so build as if it passed.

## Sources

- [HIPAA Security Rule, 45 CFR 164 Subpart C](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C) and [Breach Rule, Subpart D](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-D)
- [The proposed new Security Rule](https://www.federalregister.gov/documents/2025/01/06/2024-30983/) and [its reported delay](https://medcurity.com/hipaa-security-rule-delayed-2027/) (a company blog, not the government)
- [HHS cybersecurity goals for health care](https://hhscyber.hhs.gov/cybersecurity-performance-goals.html)
- [Texas SB 1188](https://capitol.texas.gov/tlodocs/89R/billtext/html/SB01188F.htm), [Texas HB 300](https://capitol.texas.gov/tlodocs/82R/billtext/html/HB00300F.htm), [Texas attorney general on breaches](https://texasattorneygeneral.gov/consumer-protection/data-breach-reporting)
- [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
- [Vercel on health-data agreements](https://vercel.com/docs/security/compliance)

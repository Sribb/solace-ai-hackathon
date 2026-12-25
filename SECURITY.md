# Security at Solace

Solace handles what patients tell a hospital, so this page says what protects it, what doesn't exist yet, and how to report a problem. The full to-do list is in [docs/HIPAA_CHECKLIST.md](docs/HIPAA_CHECKLIST.md).

**Where things stand:** no hospital uses Solace with real patients. The public demo runs on made-up patients only. The real-clinic setup below is built and tested in code, and isn't running anywhere yet.

## Report a problem

Email contacthelp.solace@gmail.com with what you found and how to see it. Please don't open a public issue, don't look at anyone else's data, and give us a chance to fix it before you share it. We'll reply, and we won't take action against anyone who reports in good faith.

## What the code does

### Who gets in
| Protection | Where |
|---|---|
| Staff sign in with an email link, a PIN, or their hospital's own record system | `routers/auth.py`, `routers/ehr_auth.py` |
| Clinic staff also enter a code from an authenticator app. People who sign in through their hospital's system use that hospital's own checks | `lib/second_step.py` |
| Five wrong tries in 15 minutes locks the account for 30 minutes | `lib/jwt_auth.py` |
| A session lasts 30 minutes at most, and 15 quiet minutes signs you out | `lib/jwt_auth.py`, `frontend/src/lib/session.ts` |
| Signing out, resetting someone's phone or removing them ends their sessions on the server too | `lib/sessions.py` |
| Each role can do only its own work. Only administrators manage the team | `lib/auth.py` |

### Keeping hospitals apart
| Protection | Where |
|---|---|
| Every request is tied to one hospital before anything runs | `lib/tenancy.py` |
| The patient store refuses another hospital's records even if a page forgets to check | `db/storage.py` |
| A test walks every address the server answers and fails if one skips the check | `tests/test_isolation_in_depth.py` |
| A clinic's server trusts only that clinic's own web address | `lib/site_links.py` |

### Keeping records private
| Protection | Where |
|---|---|
| Patients agree before anything goes to AI | `routers/intake.py` |
| Names, numbers and addresses that match known patterns are taken out before text goes to AI | `lib/content_guard.py` |
| A clinic's server won't start if patient data would go to an AI service outside the Amazon agreement | `lib/config.py` |
| Hospital access keys and authenticator keys are locked with a second key the database never sees | `lib/secret_box.py` |
| Photos are rebuilt from scratch, which removes location and other hidden details | `lib/uploads.py` |
| Record numbers, emails, phone numbers and tokens are kept out of server logs | `lib/log_redaction.py` |

### Knowing what happened
| Protection | Where |
|---|---|
| Staff actions are logged, even when a page forgets to | `lib/http_safety.py` |
| Each log entry is sealed to the one before it, so a changed or missing entry shows | `lib/audit_seal.py` |
| The long-term copy can't be deleted or replaced for six years | `lib/audit.py`, `scripts/setup_aws.py` |

### Stopping abuse
| Protection | Where |
|---|---|
| Hourly limits on sign-in, check-in, uploads, texts and calls | `lib/quota.py` |
| Repeated abuse blocks the sender for an hour | `lib/blocklist.py` |
| Size limits on every request, list and upload | `lib/limits.py`, `lib/http_safety.py` |
| Phone and text requests must carry Twilio's signature | `lib/twilio_webhook.py` |
| Browser rules that block outside scripts and stop other sites from framing ours | `frontend/vercel.json`, `landing/vercel.json` |

### Checking the code itself
Before each push we run the tests, look for passwords left in the code, and check our packages for known flaws. We do this by hand today. An automatic version is written and not switched on yet.

## What a clinic's Amazon setup adds

These are scripts in `scripts/`. They protect nothing until someone runs them on a clinic's account.

- `setup_security.py`: the encryption key, stored secrets and a record of every Amazon account action
- `setup_aws.py`: encrypted tables with backups, private storage, and the locked audit copy
- `setup_waf_cloudfront.py`: a firewall in front of the server
- `setup_cloudwatch_alarms.py` and `setup_security_alerts.py`: alarms and emails when something looks wrong
- `enforce_ledger_immutability.py`: stops anyone from editing the visit record

## What we don't have yet

- A signed health-data agreement with Amazon, Twilio or any hospital
- Named security and privacy officers, written policies, or staff training
- A security test by an outside company
- SOC 2, HITRUST or any other certificate
- A page where patients can download or delete their own record
- A practiced recovery from backup

## Known package flaws we accept

| Flaw | Why it can't reach us |
|---|---|
| LightGBM CVE-2026-92786 | Needs a tampered model file. We load only our own |
| LightGBM PYSEC-2024-231 | In its training server, which we don't run |
| Pillow CVE-2026-137940 | In ImageMath, which we don't use |

Checked December 24, 2026.

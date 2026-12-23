# Changelog

A truthful, dated record of Solace's development. We have **not** squashed or rewritten
history to disguise the project's age — this reflects the real `git log`.

> For UOE Summer of Code 2026 judges: Solace is an ongoing project (started April 2026),
> not a from-scratch hackathon build. See the "Provenance & what's new" section of the
> [README](README.md) for the honest accounting of what was carried over vs. improved for
> the event. **Edit the "Event window" entry below to match exactly what you worked on
> during the contest period, with dates — keep it accurate.**

## checkpoint week (December 21 to 27, 2026)

Starting point: `b9d0b9e`, December 6.

**Added**
- Safety limits under the bedside score, from the ESI Handbook 5th edition and NEWS2, with separate limits for children. They can only make a score more urgent. (`43e80a5`)
- A note that tells the nurse what was raised, why, and the source. (`d120143`)
- Hosted mode: the whole backend runs without AWS. (`cd2bd48`)
- A notice in all 20 languages that the public site is a demo. (`4ce9be1`)

**Changed**
- The queue, wait times and patient page use the newest score. A "Discharge" suggestion goes on hold when vitals make the patient more urgent. (`651ee81`)
- Check-in scoring moved out of the request handler. (`6e642e4`)
- The README shows the current app and links the current video.
- The demo points at its new backend (`29ff243`) and starts on typing instead of voice (`08e1854`).

**Fixed**
- Ten dangerous test patients went from 0 of 10 marked urgent to 10 of 10. (`43e80a5`)
- Risk scores were always blank, and Care Gaps read every patient as age 0. (`651ee81`)
- The demo board could lose a patient when two people checked in close together. (`d83afc9`)

**Not changed:** check-in from the patient's words alone still misses 48 of 190 emergencies in our held-out set, with 1 false alarm in 97.

## Event window — UOE Summer of Code 2026 (June 2026)

- **2026-06-22** — Recorded the [demo walkthrough](https://www.youtube.com/watch?v=vFjxtGklkCo); re-seeded
  and verified the live production triage board; finalized the Devpost submission.
- **2026-06-21** — Submission hardening: scrubbed stale references, added MIT `LICENSE`,
  reconciled licensing headers, corrected the ML architecture description (4-model stacked
  ensemble), documented the demo-vs-production AI path and synthetic-data caveats, fixed a
  landing-page horizontal-overflow bug, restructured the README for the live demo, and added
  this changelog + a Devpost writeup (`docs/DEVPOST.md`).

## June 2026
- Replaced the landing mockup with the full marketing site + Pricing page; SPA deep-link
  rewrites; Vercel auto-deploy from `landing/`; root + landing README handoff docs.

## May 2026 (bulk of the build)
- Served the **trained 4-model ensemble** in production + fixed `/health` detection.
- Deterministic triage **safety floor** — never down-triage life threats.
- EHR Copilot agent: chart Q&A, catch-me-up, fixable-issue scan, autopopulate.
- SMS via AWS SNS fallback when Twilio creds are absent.
- CI: bake trained ML artifacts into the Lambda image.
- Triage regex fixes (psych-crisis / suicidality detection).

## April 2026 (project inception)
- Initial Solace build: AI-assisted ER triage, patient intake, QR flow, camera/insurance
  capture, AWS deployment pipeline (container Lambda, WAF + CloudFront).

---
*This file is maintained by hand; `git log` remains the authoritative record.*

# Held-out triage evaluation (2026-12-06)

`heldout.json` holds 287 patient check-ins (190 emergencies, 97 everyday complaints) in 20 languages. They were written for the Solace CAC build (github.com/teameuphoriainv-dot/solace-cac, `backend/tests/data/heldout.json`) after its rules were frozen, and were never used to write or tune any rule, there or here.

Each check-in runs through the same code the intake endpoint runs (`backend/routers/intake.py`): the LightGBM model, the shortcut rules, the multilingual red-flag floor, and the language backstop.

| | Emergencies shown ESI 3 or calmer | Everyday shown ESI 1 or 2 |
|---|---|---|
| Model alone (intake before 2026-12-06) | 189 of 190 | 0 of 97 |
| Model + red-flag rules, AI translation off (what the live demo runs) | 48 of 190 | 1 of 97 |
| Model + red-flag rules + AI translation | 23 of 190 (English 15 of 53, other languages 8 of 137) | 1 of 97 |

Run it (from the repo root, with the backend requirements and `backend/models/` in place):

    python eval/score_offline.py eval/heldout.json eval/offline.json
    python eval/score_with_translation.py eval/heldout.json eval/offline.json eval/results.json   # needs Bedrock access

`results.json` has every check-in with its expected urgency and the score at each stage (`before`, `after`, `live`), plus the English translation where one was made.

Known problems the results show: the translation step sometimes gets a word wrong (Indonesian "dada saya", "my chest", came back as "my father"), and a translated check-in that no rule catches can land at ESI 4, below the ESI 3 it would get with translation off.

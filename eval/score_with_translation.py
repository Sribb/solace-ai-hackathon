import json, sys, time, logging, warnings, os
warnings.filterwarnings("ignore"); logging.disable(logging.WARNING)
os.environ.update(CLAUDE_PROVIDER="bedrock", CLAUDE_MODEL_OVERRIDE="us.anthropic.claude-haiku-4-5-20251001-v1:0", AWS_REGION="us-east-1")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "backend"))
from services import red_flags
from routers import intake
cases = {c["id"]: c for c in json.load(open(sys.argv[1]))["cases"]}
rows = json.load(open(sys.argv[2]))
for r in rows:
    c = cases[r["id"]]; info = c.get("medical_info") or {}
    if intake._readable_offline(r["text"], r["language"]):
        r["live"] = r["after"]; continue
    eng = None
    for attempt in range(4):
        eng = intake._translate_to_english(r["text"], r["language"])
        if eng: break
        time.sleep(3 * (attempt + 1))
    r["english"] = eng
    a = red_flags.assess(r["text"], english=eng, age=info.get("age"), pregnant=bool(info.get("pregnant")), on_blood_thinner=bool(info.get("blood_thinner_name")))
    base = r["after"] if eng is None else min(r["after"] if r["after"] < 3 else 5, 5)
    # recompute: model+rules (no backstop) with translation, backstop only if translation failed
    from services import triage
    esi = triage.predict(r["text"], {}, medical_info=info).esi_level
    from services import triage_rules
    s = triage_rules.evaluate(r["text"])
    if s and (s.esi_level < esi or (s.esi_level >= 4 and esi >= 4)): esi = s.esi_level
    esi = red_flags.most_urgent(esi, a).esi_level
    if esi > 3 and eng is None: esi = 3
    r["live"] = esi
    time.sleep(1.2)
json.dump(rows, open(sys.argv[3], "w"), ensure_ascii=False, indent=1)
em = [r for r in rows if r["kind"] == "emergency"]; ev = [r for r in rows if r["kind"] == "everyday"]
nen = [r for r in em if r["language"] != "en"]
print("live: emergencies ESI3+", sum(r["live"] >= 3 for r in em), "/", len(em), "| non-EN", sum(r["live"] >= 3 for r in nen), "/", len(nen), "| false alarms", sum(r["live"] <= 2 for r in ev), "/", len(ev), "| translations failed", sum(1 for r in rows if "english" in r and r["english"] is None))

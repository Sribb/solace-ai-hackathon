import json, sys, collections, os, logging, warnings
warnings.filterwarnings("ignore"); logging.disable(logging.WARNING)
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "backend"))
from services import triage, triage_rules, red_flags
from routers import intake
cases = json.load(open(sys.argv[1]))["cases"]
def before(text, info):
    r = triage.predict(text, {}, medical_info=info); esi = r.esi_level
    s = triage_rules.evaluate(text)
    return s.esi_level if s else esi            # old intake: shortcut always wins
def after(text, info, lang):
    r = triage.predict(text, {}, medical_info=info); esi = r.esi_level
    s = triage_rules.evaluate(text)
    if s and (s.esi_level < esi or (s.esi_level >= 4 and esi >= 4)): esi = s.esi_level
    a = red_flags.assess(text, age=info.get("age"), pregnant=bool(info.get("pregnant")), on_blood_thinner=bool(info.get("blood_thinner_name")))
    esi = red_flags.most_urgent(esi, a).esi_level
    if esi > 3 and not intake._readable_offline(text, lang): esi = 3   # no AI translation offline
    return esi
rows = []
for c in cases:
    info = c.get("medical_info") or {}; lang = c["language"]
    rows.append({**{k: c[k] for k in ("id","language","kind","max_esi","category","text")}, "before": before(c["text"], info), "after": after(c["text"], info, lang)})
json.dump(rows, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
def summarize(key):
    em = [r for r in rows if r["kind"] == "emergency"]; ev = [r for r in rows if r["kind"] == "everyday"]
    miss = sum(r[key] >= 3 for r in em); fa = sum(r[key] <= 2 for r in ev)
    under = sum(r[key] > (r["max_esi"] or 5) for r in em)
    en = [r for r in em if r["language"] == "en"]; nen = [r for r in em if r["language"] != "en"]
    print(f"{key:6}: emergencies shown ESI 3+ {miss}/{len(em)} (EN {sum(r[key]>=3 for r in en)}/{len(en)}, other {sum(r[key]>=3 for r in nen)}/{len(nen)}) | less urgent than expected {under}/{len(em)} | everyday shown ESI 1-2 {fa}/{len(ev)}")
summarize("before"); summarize("after")
print("languages:", dict(collections.Counter(r["language"] for r in rows)))

"""Standard take-home sheets, used when no AI is connected.

Short, general advice for the problems an emergency department sends home most, plus a
general sheet for everything else. A clinician reads and edits it before the patient
gets it. It never names a dose, and it is written in English only, which the caller
has to say out loud when the patient reads another language.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Sheet:
    key: str
    title: str
    words: str                       # pattern that picks this sheet
    what: str
    why: str
    expect: str
    home: tuple[str, ...]
    call_911: tuple[str, ...]
    go_to_ed: tuple[str, ...]
    call_office: tuple[str, ...]
    wound: tuple[str, ...] = field(default=())


_ALWAYS_911 = ("Trouble breathing", "Fainting, or being too sleepy to wake up")

SHEETS: tuple[Sheet, ...] = (
    Sheet("head", "Head injury", r"concussion|head injur|hit (my|his|her|their) head|head trauma",
          "Your head was hit or shaken hard. You may feel foggy, tired or sick for a while.",
          "A fall, a crash or a blow can shake the brain inside the skull.",
          "Most people feel better within a few weeks. Go back to normal slowly.",
          ("Rest today and tomorrow. Short, quiet activity is fine.", "Stay away from sports until a clinician clears you.",
           "Do not drive until your head feels clear.", "Do not drink alcohol while you have symptoms."),
          ("A seizure", "Cannot be woken up", "Weakness or numbness on one side", "Slurred speech"),
          ("A headache that keeps getting worse", "Throwing up again and again", "Confusion or acting strangely",
           "Clear fluid or blood from the nose or ears"),
          ("Symptoms last more than two weeks", "Trouble sleeping or concentrating")),
    Sheet("chest", "Chest pain", r"chest (pain|pressure|tight)|angina|costochondritis",
          "You had pain or pressure in your chest. Your care team checked you before you went home.",
          "Chest pain can come from the heart, lungs, stomach or muscles.",
          "It may come and go for a few days. New or stronger pain always needs a new check.",
          ("Rest today and add activity slowly.", "Write down when the pain comes and what you were doing.",
           "Take your medicines the way your care team told you.", "Do not smoke."),
          ("Chest pain that lasts more than a few minutes or comes back", "Pain that spreads to the arm, jaw or back",
           "A cold sweat with chest pain", *_ALWAYS_911),
          ("A racing or uneven heartbeat that does not settle", "Coughing up blood", "One leg newly swollen and sore"),
          ("The pain keeps coming back with activity", "You have questions about your heart tests")),
    Sheet("breathing", "Asthma or trouble breathing", r"asthma|wheez|short(ness)? of breath|copd|bronchitis|breathing",
          "Your airways were tight or irritated, which made it hard to breathe.",
          "Colds, smoke, dust, pets, cold air and exercise can all set it off.",
          "Breathing should get easier over a few days. A cough can last longer.",
          ("Use your inhaler the way your care team showed you.", "Stay away from smoke and strong smells.",
           "Keep your inhaler with you all the time.", "Rest and drink water."),
          ("Too short of breath to say a full sentence", "Blue or gray lips", "Your inhaler does not help", "Fainting"),
          ("You need your inhaler more often than you were told", "Fever with worse breathing"),
          ("Waking up at night coughing", "Your inhaler is running out")),
    Sheet("allergy", "Allergic reaction", r"allerg|hives|anaphyla|bee sting",
          "Your body reacted to something it did not like, such as a food, a medicine or a sting.",
          "Foods, medicines, insect stings and latex are common causes.",
          "Hives usually fade in a few days. A reaction can come back within a day.",
          ("Stay away from what caused it.", "Tell every clinic and pharmacy about this allergy.",
           "If you were given an auto-injector, carry it always.", "Cool cloths can help the itch."),
          ("Swelling of the lips, tongue or throat", "Trouble breathing or swallowing", "Fainting",
           "You had to use your auto-injector"),
          ("Hives spreading fast", "Throwing up again and again after a reaction"),
          ("Itching that keeps you awake", "You are not sure what caused it")),
    Sheet("belly", "Stomach bug", r"gastroenter|stomach (bug|flu|virus)|vomit|diarrhea|food poison|nausea",
          "Your stomach or gut is irritated, which causes throwing up, loose stools or cramps.",
          "A virus or food that went bad is the usual cause.",
          "Throwing up usually stops in a day or two. Loose stools can last a few days longer.",
          ("Take small sips of water or a rehydration drink often.", "Eat plain food when you feel ready.",
           "Wash your hands well, and do not cook for others while you are sick."),
          _ALWAYS_911,
          ("You cannot keep any fluids down", "Blood in vomit or stool", "Strong belly pain that stays in one place",
           "Very little urine, or feeling dizzy when you stand"),
          ("It lasts more than three days", "Fever for more than two days")),
    Sheet("wound", "Cut or wound", r"\bcut\b|lacerat|wound|stitch|suture|abscess|bite",
          "Your skin was cut or opened. Your care team cleaned it and may have closed it.",
          "Sharp objects, falls and bites are common causes.",
          "Most cuts close in one to two weeks. A scar can fade for months.",
          ("Rest the area and keep it raised when you can.", "Take your medicines the way your care team told you."),
          ("Bleeding that does not slow after 10 minutes of firm pressure",),
          ("Redness that spreads, or red streaks", "Pus or a bad smell", "Fever", "Numbness below the cut"),
          ("The edges come apart", "You need your stitches taken out", "You are not sure about your last tetanus shot"),
          wound=("Keep it clean and dry for the first day.", "After that, wash it gently with soap and water every day.",
                 "Put on a clean bandage daily, or when it gets wet.")),
    Sheet("burn", "Burn", r"\bburn(ed|s|t)?\b|scald",
          "Your skin was hurt by heat, a chemical or the sun.",
          "Hot liquid, a stove, steam or the sun are common causes.",
          "Small burns heal in one to three weeks.",
          ("Cool water helps early on. Do not use ice or butter.", "Do not pop blisters.",
           "Keep the healed skin out of the sun."),
          _ALWAYS_911,
          ("Redness that spreads, pus or fever", "The burn looks white, black or leathery", "Pain that keeps getting worse"),
          ("The bandage sticks or hurts to change", "It is not healing after two weeks"),
          wound=("Wash gently with mild soap and water.", "Cover it with a clean, non-stick bandage.")),
    Sheet("sprain", "Sprain, strain or bruise", r"sprain|strain|twisted|bruise|ankle|wrist|knee|shoulder|fracture|broken",
          "A muscle, joint or bone was hurt.",
          "Twisting, falling or lifting can stretch or damage it.",
          "Swelling is worst in the first two days. Many sprains heal in a few weeks.",
          ("Rest it, and keep it raised above your heart when you can.", "Use ice wrapped in a cloth for 15 minutes at a time.",
           "Keep any splint or cast dry.", "Start moving it gently when your care team says it is fine."),
          ("The bone shows through the skin",),
          ("Fingers or toes turn blue, cold or numb", "Pain gets much worse under a splint or cast",
           "You cannot put any weight on it"),
          ("It still hurts to use after a week", "Your splint or cast is loose, wet or too tight")),
    Sheet("back", "Back pain", r"back (pain|strain|spasm)|sciatica|lumbar",
          "The muscles or joints in your back are sore.",
          "Lifting, twisting or sitting for a long time can set it off.",
          "Most back pain gets better in two to six weeks.",
          ("Keep moving gently. Long bed rest makes it worse.", "Try heat or ice for 15 minutes at a time.",
           "Do not lift heavy things for now."),
          _ALWAYS_911,
          ("New weakness or numbness in a leg", "Numbness between your legs",
           "You cannot hold or pass urine or stool", "Fever with back pain"),
          ("It is not better in two weeks", "Pain that wakes you every night")),
    Sheet("headache", "Headache or migraine", r"headache|migraine",
          "You had a headache. Your care team checked you before you went home.",
          "Stress, poor sleep, skipped meals and some foods can set one off.",
          "Most headaches ease within a day or two.",
          ("Rest in a dark, quiet room.", "Drink water and eat regular meals.", "Write down what was going on when it began."),
          ("The worst headache of your life, all at once", "Weakness, slurred speech or a drooping face", "A seizure"),
          ("Fever with a stiff neck", "A headache after a head injury", "New trouble seeing"),
          ("You need pain medicine more than two days a week", "Headaches are coming more often")),
    Sheet("urine", "Urinary infection", r"\buti\b|urinary|bladder infection|kidney infection|burning (when|with) (i )?(pee|urinat)",
          "Germs got into your bladder or kidneys.",
          "Germs from the skin can travel up into the bladder.",
          "Burning usually eases within two days of starting medicine.",
          ("Take all of the medicine you were given, even when you feel better.", "Drink plenty of water.",
           "Go to the bathroom when you feel the need. Do not hold it."),
          _ALWAYS_911,
          ("Fever or chills with pain in your side or back", "You cannot keep your medicine down", "You are pregnant and have a fever"),
          ("Still burning after two days of medicine", "It keeps coming back")),
    Sheet("fever", "Cold, flu or fever", r"fever|\bflu\b|influenza|\bcold\b|viral|virus|covid|cough|sore throat|sinus|ear infection|strep",
          "Your body is fighting off an infection.",
          "A virus is the most common cause. It spreads by coughs and hands.",
          "Fever usually ends in a few days. A cough can last two weeks or more.",
          ("Rest and drink plenty of fluids.", "Stay home until you have had no fever for a day.", "Wash your hands often."),
          ("Blue or gray lips", "Hard to wake, or very confused", "Trouble breathing"),
          ("Fever with a stiff neck or a new rash", "Fever in a baby under 3 months old", "Signs of drying out, like very little urine"),
          ("Fever for more than three days", "You feel better, then get worse again")),
)

GENERAL = Sheet(
    "general", "Your care at home", "",
    "Your care team checked you and it is safe to go home.",
    "Ask your care team if you are not sure what caused your symptoms.",
    "You should slowly feel better. If you do not, you need another check.",
    ("Rest, and add activity as you feel able.", "Take your medicines the way your care team told you.",
     "Drink water and eat regular meals."),
    ("Chest pain that does not go away", "A drooping face, a weak arm or slurred speech", "Heavy bleeding", *_ALWAYS_911),
    ("Your symptoms get much worse", "A fever that will not come down", "You cannot keep fluids down"),
    ("You are not getting better", "You have a question about your medicine"),
)


def sheet_for(*texts: str) -> Sheet:
    """The sheet for the first text that names a known problem, or the general one."""
    for text in texts:
        for sheet in SHEETS:
            if re.search(sheet.words, (text or "").lower()):
                return sheet
    return GENERAL


def tiers(sheet: Sheet) -> dict[str, list[str]]:
    return {"emergency_911": list(sheet.call_911), "emergency_department": list(sheet.go_to_ed),
            "call_office": list(sheet.call_office)}


def warning_lines(sheet: Sheet) -> list[str]:
    """The same warnings as single sentences, for a text message or a printed list."""
    return ([f"{x}: call 911." for x in sheet.call_911[:3]]
            + [f"{x}: go to the emergency department." for x in sheet.go_to_ed[:3]])


def sections(sheet: Sheet, follow_up: str = "") -> list[dict[str, object]]:
    out = [
        {"key": "understanding", "title": "What is going on", "body": [sheet.what, sheet.expect]},
        {"key": "symptom_relief", "title": "At home", "body": list(sheet.home)},
        {"key": "follow_up", "title": "Follow up",
         "body": [follow_up or "See your regular doctor or clinic if you are not getting better."]},
    ]
    if sheet.wound:
        out.insert(1, {"key": "wound_care", "title": "Caring for the wound", "body": list(sheet.wound)})
    return out

"""Words a patient sees when no AI is connected: three things to do while waiting, by priority level."""
from __future__ import annotations

ESI_LABELS: dict[int, str] = {
    1: "Critical",
    2: "Emergent",
    3: "Urgent",
    4: "Less Urgent",
    5: "Non-Urgent",
}

GENERIC_PATIENT_EXPLANATION: dict[int, str] = {
    1: "Your condition needs immediate attention. Tell someone at the front desk now.",
    2: "Your condition is serious and you are a high priority. A clinician will see you very soon. Please stay seated.",
    3: "Your condition needs care today. A clinician will see you as soon as one is free.",
    4: "Your condition does not look urgent right now. You will be seen after more serious cases.",
    5: "Your condition looks minor. There may be a longer wait as more urgent patients are seen first.",
}

_BY_LEVEL: dict[str, dict[int, list[tuple[str, str]]]] = {
    "en": {
        1: [
            ("Stay still", "Do not get up or walk around. Ask someone near you to tell the front desk."),
            ("Breathe", "Slow, steady breaths. In through your nose, out through your mouth."),
            ("Stay calm", "You are a high priority. Keep still until a staff member reaches you."),
        ],
        2: [
            ("Stay seated", "Stay in your seat. Your priority level is on the staff's list. Avoid walking around."),
            ("Slow breathing", "Breathe in for 4 counts, hold for 2, out for 6. Repeat 10 times to ease tension."),
            ("Stay calm", "Help is close. Focus on slow breathing while you wait for the clinician."),
        ],
        3: [
            ("Get comfortable", "Sit upright with your back supported. If you can, keep both feet flat on the floor."),
            ("Breathe slowly", "Breathe in for 4 counts through your nose, and out for 6 through your mouth."),
            ("Ask before you eat or drink", "Check with a nurse first. Some tests and treatments need an empty stomach."),
        ],
        4: [
            ("Rest and raise it", "If an arm or leg is hurt or swollen, raise it gently above your heart while you sit."),
            ("Cool or warm", "A cool cloth can ease minor swelling. Gentle warmth helps stiff muscles."),
            ("Tell us if it gets worse", "Rest while you wait. Let a nurse know if your symptoms get worse."),
        ],
        5: [
            ("Rest", "Find a comfortable seat. The wait may be longer, as more urgent patients are seen first."),
            ("Sip water", "Small sips are fine. Avoid food unless a nurse says it's OK."),
            ("Tell us if it gets worse", "If anything changes, tell the front desk right away."),
        ],
    },
    "es": {
        1: [
            ("Quédese quieto", "No se levante ni camine. Pida a alguien cercano que avise en la recepción."),
            ("Respire", "Respiraciones lentas y constantes. Inhale por la nariz y exhale por la boca."),
            ("Mantenga la calma", "Usted es una prioridad alta. No se mueva hasta que llegue el personal."),
        ],
        2: [
            ("Permanezca sentado", "Quédese en su asiento. El personal ve su nivel de prioridad. Evite caminar."),
            ("Respiración lenta", "Inhale en 4 tiempos, sostenga 2 y exhale en 6. Repita 10 veces para aliviar la tensión."),
            ("Mantenga la calma", "La ayuda está cerca. Concéntrese en respirar despacio mientras espera al clínico."),
        ],
        3: [
            ("Póngase cómodo", "Siéntese derecho con la espalda apoyada. Si puede, apoye ambos pies en el suelo."),
            ("Respire despacio", "Inhale en 4 tiempos por la nariz y exhale en 6 por la boca."),
            ("Pregunte antes de comer o beber", "Consulte primero con enfermería. Algunas pruebas requieren el estómago vacío."),
        ],
        4: [
            ("Descanse y eleve", "Si tiene un brazo o una pierna lesionados o hinchados, elévelos por encima del corazón."),
            ("Frío o calor", "Un paño fresco alivia una hinchazón leve. Un calor suave ayuda a los músculos rígidos."),
            ("Avise si empeora", "Descanse mientras espera. Avise a enfermería si sus síntomas empeoran."),
        ],
        5: [
            ("Descanse", "Busque un asiento cómodo. La espera puede ser más larga; primero pasan los casos urgentes."),
            ("Tome sorbos de agua", "Puede tomar pequeños sorbos. Evite comer hasta que enfermería lo autorice."),
            ("Avise si empeora", "Si algo cambia, avise en la recepción de inmediato."),
        ],
    },
}

# One set that is safe at every level, for the other check-in languages.
_ANY_LEVEL: dict[str, list[tuple[str, str]]] = {
    "zh": [
        ("请坐好", "请留在座位上，尽量不要走动。"),
        ("慢慢呼吸", "用鼻子慢慢吸气，再用嘴慢慢呼气。"),
        ("情况变差请告诉我们", "如果有任何变化或感觉更糟，请马上告诉前台。"),
    ],
    "hi": [
        ("बैठे रहें", "अपनी सीट पर रहें और ज़्यादा न चलें।"),
        ("धीरे साँस लें", "नाक से धीरे साँस लें और मुँह से धीरे छोड़ें।"),
        ("तबीयत बिगड़े तो बताएँ", "कुछ बदले या तबीयत बिगड़े तो तुरंत फ्रंट डेस्क को बताएँ।"),
    ],
    "ar": [
        ("ابقَ جالسًا", "ابقَ في مقعدك وحاول ألا تمشي."),
        ("تنفس ببطء", "خذ نفسًا بطيئًا من الأنف وأخرجه ببطء من الفم."),
        ("أخبرنا إذا ساءت حالتك", "إذا تغير أي شيء أو شعرت بسوء أكثر، فأخبر الاستقبال فورًا."),
    ],
    "fr": [
        ("Restez assis", "Restez à votre place et évitez de marcher."),
        ("Respirez lentement", "Inspirez lentement par le nez et expirez lentement par la bouche."),
        ("Dites-nous si cela empire", "Si quelque chose change ou si vous vous sentez plus mal, prévenez l'accueil tout de suite."),
    ],
    "pt": [
        ("Fique sentado", "Fique no seu lugar e evite andar."),
        ("Respire devagar", "Inspire devagar pelo nariz e solte o ar devagar pela boca."),
        ("Avise se piorar", "Se algo mudar ou você se sentir pior, avise a recepção imediatamente."),
    ],
    "ru": [
        ("Не вставайте", "Оставайтесь на своём месте и старайтесь не ходить."),
        ("Дышите медленно", "Медленно вдыхайте через нос и медленно выдыхайте через рот."),
        ("Скажите, если станет хуже", "Если что-то изменится или станет хуже, сразу сообщите в регистратуру."),
    ],
    "ja": [
        ("座ってお待ちください", "席に座ったまま、歩き回らないようにしてください。"),
        ("ゆっくり呼吸する", "鼻からゆっくり吸って、口からゆっくり吐いてください。"),
        ("悪くなったら知らせる", "変化があったり、つらくなったりしたら、すぐに受付に伝えてください。"),
    ],
    "ko": [
        ("앉아 계세요", "자리에 앉아 계시고 걸어 다니지 마세요."),
        ("천천히 숨 쉬세요", "코로 천천히 들이마시고 입으로 천천히 내쉬세요."),
        ("나빠지면 알려 주세요", "변화가 있거나 더 안 좋아지면 바로 안내 데스크에 알리세요."),
    ],
    "vi": [
        ("Hãy ngồi yên", "Hãy ở tại chỗ và cố gắng không đi lại."),
        ("Thở chậm", "Hít vào chậm bằng mũi và thở ra chậm bằng miệng."),
        ("Báo nếu nặng hơn", "Nếu có gì thay đổi hoặc thấy nặng hơn, hãy báo ngay cho quầy tiếp tân."),
    ],
    "de": [
        ("Bleiben Sie sitzen", "Bleiben Sie auf Ihrem Platz und gehen Sie möglichst nicht umher."),
        ("Atmen Sie langsam", "Atmen Sie langsam durch die Nase ein und durch den Mund aus."),
        ("Melden Sie sich, wenn es schlimmer wird", "Wenn sich etwas ändert oder es Ihnen schlechter geht, sagen Sie sofort am Empfang Bescheid."),
    ],
    "it": [
        ("Resti seduto", "Resti al suo posto e cerchi di non camminare."),
        ("Respiri lentamente", "Inspiri lentamente dal naso ed espiri lentamente dalla bocca."),
        ("Ci dica se peggiora", "Se qualcosa cambia o si sente peggio, avvisi subito l'accettazione."),
    ],
    "tr": [
        ("Oturmaya devam edin", "Yerinizde kalın ve dolaşmamaya çalışın."),
        ("Yavaş nefes alın", "Burnunuzdan yavaşça nefes alın, ağzınızdan yavaşça verin."),
        ("Kötüleşirse söyleyin", "Bir şey değişirse veya kötüleşirseniz hemen danışmaya haber verin."),
    ],
    "pl": [
        ("Nie wstawaj", "Zostań na swoim miejscu i staraj się nie chodzić."),
        ("Oddychaj powoli", "Wdychaj powoli nosem i wydychaj powoli ustami."),
        ("Powiedz, jeśli będzie gorzej", "Jeśli coś się zmieni lub poczujesz się gorzej, od razu powiedz w rejestracji."),
    ],
    "fa": [
        ("نشسته بمانید", "سر جای خود بمانید و سعی کنید راه نروید."),
        ("آرام نفس بکشید", "آهسته از بینی نفس بکشید و آهسته از دهان بیرون دهید."),
        ("اگر بدتر شد بگویید", "اگر چیزی تغییر کرد یا بدتر شدید، فوراً به پذیرش بگویید."),
    ],
    "ur": [
        ("بیٹھے رہیں", "اپنی جگہ پر رہیں اور چلنے پھرنے سے بچیں۔"),
        ("آہستہ سانس لیں", "ناک سے آہستہ سانس لیں اور منہ سے آہستہ چھوڑیں۔"),
        ("طبیعت بگڑے تو بتائیں", "کچھ بدلے یا طبیعت بگڑے تو فوراً استقبالیہ کو بتائیں۔"),
    ],
    "id": [
        ("Tetap duduk", "Tetap di tempat duduk Anda dan usahakan tidak berjalan-jalan."),
        ("Bernapas perlahan", "Tarik napas perlahan lewat hidung, lalu embuskan perlahan lewat mulut."),
        ("Beri tahu jika memburuk", "Jika ada perubahan atau Anda merasa lebih buruk, segera beri tahu resepsionis."),
    ],
    "tl": [
        ("Manatiling nakaupo", "Manatili sa upuan mo at iwasang maglakad-lakad."),
        ("Huminga nang dahan-dahan", "Huminga nang dahan-dahan sa ilong at ilabas nang dahan-dahan sa bibig."),
        ("Sabihan kami kung lumala", "Kung may magbago o lumala ang pakiramdam mo, sabihan agad ang front desk."),
    ],
    "bn": [
        ("বসে থাকুন", "নিজের আসনে থাকুন এবং হাঁটাহাঁটি করবেন না।"),
        ("ধীরে শ্বাস নিন", "নাক দিয়ে ধীরে শ্বাস নিন এবং মুখ দিয়ে ধীরে ছাড়ুন।"),
        ("খারাপ হলে জানান", "কিছু বদলালে বা আরও খারাপ লাগলে সঙ্গে সঙ্গে ফ্রন্ট ডেস্কে জানান।"),
    ],
}


def comfort_cards(esi_level: int, language: str = "en") -> list[dict[str, str]]:
    """Exactly three cards in the patient's language."""
    lang = (language or "en").lower().split("-")[0]
    cards = _ANY_LEVEL.get(lang)
    if cards is None:
        levels = _BY_LEVEL.get(lang, _BY_LEVEL["en"])
        cards = levels.get(esi_level, levels[3])
    return [{"title": title, "instruction": instruction} for title, instruction in cards]

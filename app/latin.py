"""Arabic name -> a Latin spelling, offline, the way Algerian civil status usually writes it.

This is a guess. The same Arabic name has several official spellings (محمد is MOHAMED, MOHAMMED
or MHAMED), so the back of the card always wins and a person must compare the guess.

Order: names already saved on this PC, then the list below, then letter-by-letter rules.
"""

import re
import unicodedata

NAMES = """
محمد MOHAMED|احمد AHMED|امحمد MHAMED|محمود MAHMOUD|حامد HAMED|حميد HAMID|حمزه HAMZA|حماده HAMADA|علي ALI|عمر OMAR|عثمان OTHMANE
يوسف YOUCEF|ياسين YACINE|امين AMINE|ايمن AYMEN|انس ANES|اسامه OUSSAMA|اسلام ISLAM|اسماعيل ISMAIL|ابراهيم IBRAHIM|براهيم BRAHIM
اسحاق ISHAK|ادم ADEM|ادريس IDRIS|الياس ILYES|اكرم AKRAM|انور ANOUAR|ايوب AYOUB|بلال BILLEL|بشير BACHIR|بدر BADR|بوعلام BOUALEM
بلقاسم BELKACEM|بومدين BOUMEDIENE|بوزيد BOUZID|توفيق TOUFIK|جمال DJAMEL|جلال DJALLEL|جيلالي DJILALI|جلول DJELLOUL|جعفر DJAAFAR
حسين HOCINE|حسان HASSANE|حسن HASSEN|حكيم HAKIM|حبيب HABIB|حسام HOUSSAM|خالد KHALED|خليل KHALIL|خليفه KHELIFA|خير KHEIR|داود DAOUD
رابح RABAH|رشيد RACHID|رضا REDHA|رضوان REDOUANE|رياض RIADH|رفيق RAFIK|رمضان RAMDANE|رمزي RAMZI|رؤوف RAOUF|زكرياء ZAKARIA|زكريا ZAKARIA
زهير ZOUHIR|زين ZINE|زبير ZOUBIR|زياد ZIAD|سعيد SAID|سمير SAMIR|سليم SALIM|سليمان SLIMANE|سفيان SOFIANE|سيف SEIF|سعد SAAD|سالم SALEM
سامي SAMI|شريف CHERIF|شعبان CHABANE|شكيب CHAKIB|شمس CHEMS|صالح SALAH|صلاح SALAH|صابر SABER|صهيب SOHAIB|طارق TAREK|طه TAHA|طيب TAYEB
طاهر TAHAR|عادل ADEL|عمار AMAR|عماد IMAD|عيسي AISSA|عياش AYACHE|عباس ABBAS|عبدو ABDOU|عز AZZE|عصام ISSAM|عقبه OKBA|علاء ALAA|عامر AMEUR
عاشور ACHOUR|غاني GHANI|فاتح FATEH|فارس FARES|فؤاد FOUAD|فواد FOUAD|فريد FARID|فيصل FAYCAL|فوزي FAOUZI|فتحي FETHI|فضيل FOUDIL|قاسم KACEM
قدور KADDOUR|قويدر KOUIDER|كريم KARIM|كمال KAMEL|لخضر LAKHDAR|لطفي LOTFI|لعربي LARBI|لزهر LAZHAR|ماسينيسا MASSINISSA|مبارك MEBAREK
مختار MOKHTAR|مراد MOURAD|مروان MEROUANE|مسعود MESSAOUD|مصطفي MUSTAPHA|معمر MAAMAR|منير MOUNIR|مهدي MEHDI|موسي MOUSSA|مولود MOULOUD
ميلود MILOUD|نبيل NABIL|نجيب NADJIB|نذير NADIR|نصر NASR|ناصر NACER|نسيم NASSIM|نور NOUR|نوفل NAOUFEL|هشام HICHAM|هواري HOUARI|هارون HAROUN
وليد WALID|وسيم WASSIM|وائل WAIL|يحيي YAHIA|يحي YAHIA|يونس YOUNES|يزيد YAZID|يعقوب YAKOUB|يسين YACINE|يوغرطه YOUGOURTHA
فاطمه FATIMA|فاطنه FATNA|زهراء ZOHRA|زهره ZOHRA|زهور ZOHOUR|عائشه AICHA|عايشه AICHA|خديجه KHADIDJA|خيره KHEIRA|مريم MERIEM|امينه AMINA|امنه AMNA
اميره AMIRA|امال AMEL|امل AMEL|اسماء ASMA|اسمهان ISMAHANE|ايمان IMANE|ايه AYA|احلام AHLEM|الهام ILHEM|بشري BOUCHRA|بختة BAKHTA|بخته BAKHTA
جميله DJAMILA|جويده DJOUIDA|جهيده DJAHIDA|حوريه HOURIA|حفيظه HAFIDA|حليمه HALIMA|حياه HAYAT|حياة HAYAT|حنان HANANE|حسيبه HASSIBA|حسينه HASSINA
دليله DALILA|دنيا DOUNIA|رانيا RANIA|ربيعه RABIA|رحمه RAHMA|رزيقه REZKIA|رشيده RACHIDA|رقيه ROKIA|ريم RIM|ريان RAYANE|زينب ZINEB|زوبيده ZOUBIDA
زهيه ZAHIA|سارة SARA|ساره SARA|سعاد SOUAD|سعيده SAIDA|سعديه SAADIA|سلمي SELMA|سميره SAMIRA|سميه SOUMIA|سمية SOUMIA|سهام SIHEM|سهيله SOUHILA
سناء SANA|سليمه SALIMA|شهرزاد CHAHRAZED|شيماء CHAIMA|شهيناز CHAHINEZ|صبرينه SABRINA|صباح SABAH|صفيه SAFIA|صليحه SALIHA|عقيله AKILA|عتيقه ATIKA
غنيه GHANIA|فتيحه FATIHA|فضيله FADILA|فريده FARIDA|فوزيه FOUZIA|فله FELLA|كريمه KARIMA|كنزه KENZA|كوثر KAOUTHER|كهينه KAHINA|لامية LAMIA|لاميه LAMIA
لبني LOUBNA|لويزه LOUIZA|ليلي LEILA|ليندة LINDA|لينده LINDA|لينا LINA|مليكه MALIKA|منال MANEL|مني MOUNA|منيره MOUNIRA|مسعوده MESSAOUDA|مباركه MEBARKA
مروه MAROUA|ملاك MALAK|نادیه NADIA|ناديه NADIA|نجاه NADJET|نجاة NADJET|نعيمه NAIMA|نصيره NASSIRA|نسرين NESRINE|نوال NAWEL|نوره NORA|نجمه NEDJMA
نريمان NARIMANE|نزيهه NAZIHA|هاجر HADJER|هدي HOUDA|هناء HANA|هند HIND|هبه HIBA|وداد WIDAD|ورده OUARDA|وفاء WAFA|وهيبه WAHIBA|يمينه YAMINA|يسري YOUSRA
الدين EDDINE|الله ALLAH|النور ENNOUR|الهدي EL HOUDA|الزهراء ZOHRA|الزهره ZOHRA|سي SI|حاج HADJ|الحاج EL HADJ|ايت AIT|اولاد OULED|شيخ CHEIKH|قاده KADA
منصوري MANSOURI|سعيدي SAIDI|زروقي ZERROUKI|حمادي HAMADI|بوعزيز BOUAZIZ|دحمان DAHMANE|دحماني DAHMANI|بلعيد BELAID|بوشارب BOUCHAREB
بوضياف BOUDIAF|مزيان MEZIANE|زيتوني ZITOUNI|شاوش CHAOUCH|شاوي CHAOUI|قاسي KACI|قاسمي KACEMI|عيساوي AISSAOUI|موساوي MOUSSAOUI|عيساني AISSANI
رحماني RAHMANI|رحموني RAHMOUNI|حداد HADDAD|حمودي HAMOUDI|حمدي HAMDI|خلفاوي KHALFAOUI|خليفي KHELIFI|مرابط MERABET|مسعودي MESSAOUDI|سليماني SLIMANI
يوسفي YOUSFI|يحياوي YAHIAOUI|ابراهيمي IBRAHIMI|براهيمي BRAHIMI|شرقي CHERGUI|غربي GHARBI|قرفي GUERFI|لعمري LAMRI|مقراني MOKRANI|بوخاري BOUKHARI
"""

ALWAYS = "Guessed from the Arabic name. Compare with the back of the card"
FIELDS = {f"{who}_ar": f"{who}_fr" for who in
          ("last_name", "first_name", "father_first", "mother_last", "mother_first")}

_SAME = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ة": "ه", "ک": "ك"})
_CONSONANTS = {"ب": "B", "ت": "T", "ث": "T", "ج": "DJ", "ح": "H", "خ": "KH", "د": "D", "ذ": "D", "ر": "R",
               "ز": "Z", "س": "S", "ش": "CH", "ص": "S", "ض": "D", "ط": "T", "ظ": "D", "غ": "GH", "ف": "F",
               "ق": "K", "ك": "K", "ل": "L", "م": "M", "ن": "N", "ه": "H", "گ": "G", "ڤ": "V", "پ": "P"}


def key(arabic: str) -> str:
    """One spelling for matching: no vowel marks, one form of alef, ya and ta marbuta."""
    text = re.sub(r"[\u0640\u064b-\u065f\u0670]", "", unicodedata.normalize("NFKC", arabic or "")).translate(_SAME)
    return " ".join(re.sub(r"[^\u0621-\u064a\u06a4\u06af\u067e ]", " ", text).split())


_LIST: dict[str, str] = {}
for _pair in NAMES.replace("\n", "|").split("|"):
    if _pair:
        _ar, _, _fr = _pair.partition(" ")
        _LIST.setdefault(key(_ar), _fr)


def by_letters(word: str) -> str:
    """Fallback for a name nobody listed: كحلوش -> KAHLOUCH."""
    if word.startswith("ال") and len(word) > 4:
        return "EL " + spell(word[2:])
    sounds: list[tuple[str, bool]] = []  # (letters, is it a vowel)
    for i, c in enumerate(word):
        before_vowel = word[i + 1:i + 2] in ("ا", "و", "ي") and i + 1 < len(word)
        after_vowel = bool(sounds) and sounds[-1][1]
        last = i == len(word) - 1
        if c in _CONSONANTS and not (c == "ه" and last and i):
            sounds.append((_CONSONANTS[c], False))
        elif c == "ه":
            sounds.append(("A", True))
        elif c == "ا":
            if not (after_vowel and sounds[-1][0] == "A"):
                sounds.append(("A", True))
        elif c == "ع":
            if not (after_vowel and sounds[-1][0] == "A") and word[i + 1:i + 2] != "ا":
                sounds.append(("A", True))
        elif c in "وؤ":
            sounds.append(("OU", True))
        elif c in "يئ":
            sounds.append(("Y", False) if (i == 0 or after_vowel) and before_vowel else ("I", True))
    out = ""
    for i, (s, vowel) in enumerate(sounds):
        following = sounds[i + 1] if i + 1 < len(sounds) else None
        open_before = out[-1:] in tuple("AEIOU")
        if s == "S" and open_before and following and following[1]:
            s = "SS"  # French reads a single S between vowels as Z
        out += s
        if not vowel and following and not following[1] and not open_before:
            out += "A"  # short vowels are not written in Arabic
    return re.sub(r"(I|OU|A)N$", r"\1NE", out) if len(out) > 3 else out


def spell(word: str, learned: dict[str, str] | None = None) -> str:
    if hit := (learned or {}).get(word) or _LIST.get(word):
        return hit
    for prefix, latin in (("بن", "BEN"), ("بو", "BOU"), ("بل", "BEL")):
        if word.startswith(prefix) and word[2:] in _LIST and len(word) > 4:
            return latin + _LIST[word[2:]]
    return by_letters(word)


def learn(people) -> dict[str, str]:
    """Spellings from saved customers: whole names, and single words when both sides line up."""
    votes: dict[str, dict[str, int]] = {}
    for p in people:
        for ar, fr in FIELDS.items():
            a, f = key(p.get(ar) or ""), " ".join((p.get(fr) or "").upper().split())
            if not a or not f:
                continue
            pairs = {(a, f)}
            if len(a.split()) == len(f.split()):
                pairs |= set(zip(a.split(), f.split()))
            for k, v in pairs:
                votes.setdefault(k, {}).setdefault(v, 0)
                votes[k][v] += 1
    return {k: max(v, key=v.get) for k, v in votes.items()}


def to_latin(arabic: str, learned: dict[str, str] | None = None) -> str:
    name = key(arabic)
    if learned and name in learned:
        return learned[name]
    out, words, i = [], name.split(), 0
    while i < len(words):
        w, following = words[i], words[i + 1] if i + 1 < len(words) else ""
        if w == "عبد" and following:  # عبد القادر -> ABDELKADER, عبد الرحمان -> ABDERRAHMANE
            out.append(_abd(following, learned))
            i += 2
        elif w.startswith("عبدال") and len(w) > 6:
            out.append(_abd(w[3:], learned))
            i += 1
        elif w == "بن" and following.startswith("عبد"):  # بن عبد الله -> BENABDELLAH
            size = 2 if following == "عبد" else 1
            out.append("BEN" + to_latin(" ".join(words[i + 1:i + 1 + size]), learned).replace(" ", ""))
            i += 1 + size
        elif w in ("بن", "بو") and following and not (learned or {}).get(w):  # بن علي -> BENALI
            out.append({"بن": "BEN", "بو": "BOU"}[w] + spell(following, learned).replace(" ", ""))
            i += 2
        else:
            out.append(spell(w, learned))
            i += 1
    return " ".join(out)


_ABD = {"رحمان": "ABDERRAHMANE", "رحمن": "ABDERRAHMANE", "رحيم": "ABDERRAHIM", "رزاق": "ABDERREZAK",
        "رزاڤ": "ABDERREZAK", "رؤوف": "ABDERRAOUF", "سلام": "ABDESSELAM", "صمد": "ABDESSAMED", "نور": "ABDENNOUR",
        "ناصر": "ABDENNACER", "نبي": "ABDENNEBI", "له": "ABDELLAH", "لطيف": "ABDELLATIF", "قادر": "ABDELKADER",
        "حق": "ABDELHAK", "حفيظ": "ABDELHAFID", "وهاب": "ABDELOUAHAB", "عزيز": "ABDELAZIZ", "غاني": "ABDELGHANI",
        "غني": "ABDELGHANI", "مجيد": "ABDELMADJID", "مالك": "ABDELMALEK", "مومن": "ABDELMOUMENE",
        "مؤمن": "ABDELMOUMENE", "جليل": "ABDELDJALIL", "باسط": "ABDELBASSET", "نعيم": "ABDENNAIM"}


def _abd(rest: str, learned: dict[str, str] | None) -> str:
    if not rest.startswith("ال"):
        return "ABD " + spell(rest, learned)
    rest = rest[2:]
    return _ABD.get(rest) or "ABDEL" + spell(rest, learned).replace(" ", "")


def suggest(fields: dict, people=()) -> dict[str, str]:
    """Latin spellings for every Arabic name that has no Latin one yet."""
    todo = {fr: fields[ar] for ar, fr in FIELDS.items() if fields.get(ar) and not fields.get(fr)}
    learned = learn(people) if todo else {}
    return {fr: s for fr, ar in todo.items() if (s := to_latin(ar, learned))}

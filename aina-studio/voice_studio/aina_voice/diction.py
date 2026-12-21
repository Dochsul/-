"""Russian diction front-end: turns written text into text a TTS model reads like a professional narrator.

Steps (each one is optional and testable on its own):
  1. typography   — quotes, dashes, ellipses, spaces;
  2. user lexicon — the owner's pronunciation dictionary (terms, names, units; see text.apply_dictionary);
  3. numbers      — years, dates, percents, plain numbers -> words with the right case (num2words);
  4. acronyms     — «ДНК» -> «дэ-эн-ка», «BTK» -> «би-ти-кей» (letters spelled as a Russian speaker says them);
  5. stress       — ё restoration and word stress from context (RUAccent, MIT, offline, CPU), then the
                    owner's stress lexicon («Л+андвер») wins over the model.

How stress reaches the TTS model is chosen by `stress_mode`, measured in docs/10-voice-quality.md:
  "yo"    — only ё is written (always stressed in Russian, unambiguous for any model);
  "acute" — ё plus a combining acute accent (U+0301) on every word of 2+ syllables;
  "lex"   — ё plus acute accents only on words from the stress lexicon and on homographs;
  "none"  — leave the text as written.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

VOWELS = "аеёиоуыэюяАЕЁИОУЫЭЮЯ"
ACUTE = "\u0301"

# Letter names as Russian speakers spell acronyms out loud.
RU_LETTERS = {"А": "а", "Б": "бэ", "В": "вэ", "Г": "гэ", "Д": "дэ", "Е": "е", "Ё": "ё", "Ж": "жэ", "З": "зэ",
              "И": "и", "Й": "й", "К": "ка", "Л": "эл", "М": "эм", "Н": "эн", "О": "о", "П": "пэ", "Р": "эр",
              "С": "эс", "Т": "тэ", "У": "у", "Ф": "эф", "Х": "ха", "Ц": "цэ", "Ч": "чэ", "Ш": "ша", "Щ": "ща",
              "Э": "э", "Ю": "ю", "Я": "я"}
EN_LETTERS = {"A": "эй", "B": "би", "C": "си", "D": "ди", "E": "и", "F": "эф", "G": "джи", "H": "эйч", "I": "ай",
              "J": "джей", "K": "кей", "L": "эл", "M": "эм", "N": "эн", "O": "оу", "P": "пи", "Q": "кью",
              "R": "ар", "S": "эс", "T": "ти", "U": "ю", "V": "ви", "W": "дабл-ю", "X": "экс", "Y": "уай",
              "Z": "зед"}
# Acronyms read as words, not letter by letter.
READ_AS_WORD = {"ВОЗ": "воз", "НАТО": "нато", "МИД": "мид", "ВУЗ": "вуз", "ГОСТ": "гост", "СИБР": "сибр",
                "ЮНЕСКО": "юнеско", "NASA": "наса", "NATO": "нато", "COVID": "ковид"}
# Acronyms whose letters Russians say in a fixed way different from the plain rule.
FIXED_ACRONYMS = {"США": "сэ-шэ-а", "СССР": "эс-эс-эс-эр", "ФБР": "эф-бэ-эр", "ЦРУ": "цэ-эр-у",
                  "ДНК": "дэ-эн-ка", "РНК": "эр-эн-ка", "ВВС": "вэ-вэ-эс", "МВД": "эм-вэ-дэ",
                  "ФСБ": "эф-эс-бэ", "КГБ": "ка-гэ-бэ", "ООН": "о-о-эн", "ЕС": "е-эс", "ЖКТ": "жэ-ка-тэ"}

MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
              "ноября", "декабря"]

# Common homographs: RUAccent decides from context; these are forced into acute marks in "lex" mode.
HOMOGRAPHS = {"замок", "замки", "мука", "муки", "орган", "органы", "атлас", "хлопок", "ирис", "кружки",
              "стрелки", "уже", "пропасть", "засыпать", "сорок", "полки", "дорога", "белки", "руки",
              "дома", "окна", "голубой", "больше", "вести", "трусы", "душу", "плачу", "парить", "стоит",
              "все", "своей", "кто-то"}


# ---------------------------------------------------------------- typography
def typography(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("…", "...")
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"\s*[—–]\s*", " — ", text)       # one style of dash, with spaces (a breath point)
    text = re.sub(r'"([^"]+)"', r"«\1»", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


# ---------------------------------------------------------------- numbers
def _n2w(n: int, to: str = "cardinal") -> str:
    from num2words import num2words
    return num2words(n, lang="ru", to=to)


def _ordinal_case(word: str, case: str, gender: str = "m") -> str:
    """Inflect the last word of a Russian ordinal (nominative masculine) into another case."""
    parts = word.split(" ")
    last = parts[-1]
    soft = last.endswith("ий") and last != "второй" and not last.endswith("кий")  # третий
    stem = last[:-2]
    if case == "prep":                       # в ... году
        new = stem + ("ьем" if soft else "ом")
    elif case == "gen":                      # ... года, ... января
        new = stem + ("ьего" if soft else "ого")
    elif case == "nom_n":                    # пятнадцатое января
        new = stem + ("ье" if soft else "ое")
    else:
        new = last
    parts[-1] = new
    return " ".join(parts)


def numbers(text: str) -> str:
    def year(m):
        prep, n, word = m.group(1) or "", int(m.group(2)), m.group(3)
        w = word.lower()
        case = "prep" if w in ("году",) else "gen" if w in ("года",) else "nom"
        if w.startswith("год") and w not in ("году", "года", "год"):
            case = "gen"
        spoken = _ordinal_case(_n2w(n, "ordinal"), case) if case != "nom" else _n2w(n, "ordinal")
        return f"{prep}{spoken} {word}"

    text = re.sub(r"(\b[Вв]\s)?\b(\d{3,4})\s+(году|года|год|годов|годах)\b", year, text)

    def date(m):
        d, month = int(m.group(1)), m.group(2)
        before = text[:m.start()].rstrip()
        sentence_start = before == "" or before[-1] in ".!?"
        out = f"{_ordinal_case(_n2w(d, 'ordinal'), 'nom_n' if sentence_start else 'gen')} {month}"
        return out[0].upper() + out[1:] if sentence_start else out

    text = re.sub(r"\b(\d{1,2})\s+(" + "|".join(MONTHS_GEN) + r")\b", date, text)

    def percent(m):
        num = m.group(1)
        if re.search(r"[.,]", num):
            whole, frac = re.split(r"[.,]", num)
            return f"{_n2w(int(whole))} целых {_n2w(int(frac))} десятых процента" if len(frac) == 1 else m.group(0)
        n = int(num)
        form = "процент" if n % 10 == 1 and n % 100 != 11 else \
            "процента" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "процентов"
        return f"{_n2w(n)} {form}"

    text = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", percent, text)
    text = re.sub(r"\b\d+\b", lambda m: _n2w(int(m.group(0))), text)
    return re.sub(r"(^|[.!?]\s+)([а-яё])", lambda m: m.group(1) + m.group(2).upper(), text)


# ---------------------------------------------------------------- acronyms
def acronyms(text: str) -> str:
    def ru(m):
        w = m.group(0)
        if w in READ_AS_WORD:
            return READ_AS_WORD[w]
        if w in FIXED_ACRONYMS:
            return FIXED_ACRONYMS[w]
        return "-".join(RU_LETTERS.get(ch, ch.lower()) for ch in w)

    def en(m):
        w = m.group(0)
        if w in READ_AS_WORD:
            return READ_AS_WORD[w]
        return "-".join(EN_LETTERS.get(ch, ch) for ch in w)

    text = re.sub(r"\b[А-ЯЁ]{2,5}\b", ru, text)
    text = re.sub(r"\b[A-Z]{2,5}\b", en, text)
    return text


# ---------------------------------------------------------------- stress
class _Accentizer:
    _inst = None
    _lock = threading.Lock()

    @classmethod
    def get(cls):
        with cls._lock:
            if cls._inst is None:
                from ruaccent import RUAccent
                acc = RUAccent()
                acc.load(omograph_model_size=os.environ.get("AINA_RUACCENT_MODEL", "turbo3.1"),
                         use_dictionary=True, tiny_mode=False,
                         workdir=os.environ.get("AINA_RUACCENT_DIR") or None)
                cls._inst = acc
            return cls._inst


def available() -> bool:
    try:
        import ruaccent  # noqa: F401
        return True
    except ImportError:
        return False


def _plus_to_marks(s: str, keep_acute) -> str:
    """'зам+ок' -> 'замо́к' (or 'замок' when keep_acute(word) is False); '+ё' -> 'ё'."""
    out = []
    for token in re.split(r"(\s+)", s):
        word = token.replace("+", "")
        keep = keep_acute(word)
        res, i = [], 0
        while i < len(token):
            c = token[i]
            if c == "+" and i + 1 < len(token) and token[i + 1] in VOWELS:
                v = token[i + 1]
                res.append(v if (v in "ёЁ" or not keep) else v + ACUTE)
                i += 2
                continue
            if c != "+":
                res.append(c)
            i += 1
        out.append("".join(res))
    return "".join(out)


def _syllables(word: str) -> int:
    return sum(ch in VOWELS for ch in word)


def stress(text: str, mode: str = "yo", lexicon: dict[str, str] | None = None) -> str:
    """Add ё and stress marks. lexicon: {"Ландвер": "Л+андвер"} — the owner's corrections win."""
    if mode == "none":
        return text
    marked = _Accentizer.get().process_all(text)
    lex = {k.lower(): v for k, v in (lexicon or {}).items()}

    def fix(m):
        raw = m.group(0)
        key = raw.replace("+", "").lower()
        if key in lex:
            v = lex[key]
            return v[0].upper() + v[1:] if raw.replace("+", "")[:1].isupper() else v
        return raw

    marked = re.sub(r"[+\w\-]+", fix, marked)
    lex_words = set(lex)

    def keep(word: str) -> bool:
        w = re.sub(r"[^\w\-]", "", word).lower()
        if _syllables(w) < 2:
            return False
        if mode == "acute":
            return True
        if mode == "lex":
            return w in lex_words or w in HOMOGRAPHS
        return False

    return _plus_to_marks(marked, keep)


# ---------------------------------------------------------------- lexicon files
def load_stress_lexicon(*dirs: Path | None) -> dict[str, str]:
    """Built-in stress lexicon + the owner's (owner wins). File: <dir>/stress_ru.json, {"слово": "сл+ово"}."""
    merged: dict[str, str] = {}
    for d in (Path(__file__).parent / "dictionaries", *dirs):
        if d is None:
            continue
        f = Path(d) / "stress_ru.json"
        if f.exists():
            merged.update(json.loads(f.read_text(encoding="utf-8")))
    return merged


def prepare(text: str, language: str = "ru", stress_mode: str = "yo", lexicon: dict | None = None) -> str:
    """Full written-to-spoken conversion. Non-Russian text only gets typography."""
    text = typography(text)
    if language != "ru":
        return text
    text = numbers(text)
    text = acronyms(text)
    if stress_mode != "none" and available():
        text = stress(text, stress_mode, lexicon)
    return text


def strip_marks(text: str) -> str:
    return text.replace(ACUTE, "").replace("+", "")

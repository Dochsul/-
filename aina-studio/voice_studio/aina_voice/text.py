"""Text preparation: pronunciation dictionaries, pause markup, chunking, dialogue scripts.

Pause markup inside text:  [pause 0.8]  or  [pause 800ms]  or  [пауза 1]
Dialogue script lines:     Speaker: text
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DICT_DIR = Path(__file__).parent / "dictionaries"

_PAUSE_RE = re.compile(r"\[(?:pause|пауза)\s*=?\s*(\d+(?:[.,]\d+)?)\s*(ms|s|мс|с)?\]", re.IGNORECASE)
_SENTENCE_RE = re.compile(r"(?<=[.!?…»])\s+")
_CLAUSE_RE = re.compile(r"(?<=[,;:—])\s+")


@dataclass
class Segment:
    kind: str  # "text" | "pause"
    text: str = ""
    seconds: float = 0.0


def load_dictionary(language: str, extra_dir: Path | None = None) -> dict[str, str]:
    """Built-in medical/nutrition dictionary + the user's own overrides (user wins)."""
    merged: dict[str, str] = {}
    for d in (DEFAULT_DICT_DIR, extra_dir):
        if d is None:
            continue
        f = Path(d) / f"{language}.json"
        if f.exists():
            merged.update(json.loads(f.read_text(encoding="utf-8")))
    return merged


_NUM_BEFORE = re.compile(r"(\d+(?:[.,]\d+)?)\s*$")


def _plural_form(number: str, forms: list[str]) -> str:
    """forms = [one, few, many] (Russian: миллиграмм / миллиграмма / миллиграммов)."""
    if len(forms) == 2:  # [singular, plural]: "1 milligram"; French "1,5 milligramme"; English "1.5 milligrams"
        return forms[0] if number == "1" or re.fullmatch(r"[01],\d+", number) else forms[1]
    if re.search(r"[.,]", number):
        return forms[1]  # 2,5 миллиграмма
    n = int(number)
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def apply_dictionary(text: str, dictionary: dict[str, str | list[str]]) -> str:
    """Replace terms with their spoken form.

    A value may be a string, or a list of number-agreeing forms for units
    (["миллиграмм", "миллиграмма", "миллиграммов"]): the form is chosen from the number before it.
    Case-sensitive on purpose: the acronym "WHO" must not replace the English word "who".
    """
    # Longest terms first so "мг/дл" wins over "мг".
    for term in sorted(dictionary, key=len, reverse=True):
        pattern = r"(?<![\w])" + re.escape(term) + r"(?![\w])"
        value = dictionary[term]

        def repl(m, value=value):
            if isinstance(value, str):
                return value
            num = _NUM_BEFORE.search(m.string[:m.start()])
            return _plural_form(num.group(1), value) if num else value[-1]

        text = re.sub(pattern, repl, text)
    return text


def parse_pauses(text: str) -> list[Segment]:
    segments: list[Segment] = []
    pos = 0
    for m in _PAUSE_RE.finditer(text):
        before = text[pos:m.start()].strip()
        if before:
            segments.append(Segment("text", before))
        value = float(m.group(1).replace(",", "."))
        unit = (m.group(2) or "s").lower()
        seconds = value / 1000.0 if unit in ("ms", "мс") else value
        segments.append(Segment("pause", seconds=min(seconds, 10.0)))
        pos = m.end()
    rest = text[pos:].strip()
    if rest:
        segments.append(Segment("text", rest))
    return segments


def chunk_text(text: str, max_chars: int = 280) -> list[str]:
    """Split long text into sentence-aligned chunks the TTS models handle reliably."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks: list[str] = []
    current = ""
    for sentence in _SENTENCE_RE.split(text):
        pieces = [sentence]
        if len(sentence) > max_chars:
            pieces = _split_long(sentence, max_chars)
        for piece in pieces:
            if current and len(current) + 1 + len(piece) > max_chars:
                chunks.append(current)
                current = piece
            else:
                current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


def _split_long(sentence: str, max_chars: int) -> list[str]:
    parts: list[str] = []
    current = ""
    for clause in _CLAUSE_RE.split(sentence):
        while len(clause) > max_chars:  # no punctuation at all: cut on a space
            cut = clause.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            parts.append(clause[:cut].strip())
            clause = clause[cut:].strip()
        if current and len(current) + 1 + len(clause) > max_chars:
            parts.append(current)
            current = clause
        else:
            current = f"{current} {clause}".strip()
    if current:
        parts.append(current)
    return parts


_DIALOGUE_RE = re.compile(r"^\s*([^:\n]{1,40}):\s*(.+?)\s*$")


def parse_dialogue(script: str) -> list[tuple[str, str]]:
    """'Mimo: Привет!' lines -> [(speaker, text)]. Lines without a speaker continue the previous line."""
    lines: list[tuple[str, str]] = []
    for raw in script.splitlines():
        if not raw.strip():
            continue
        m = _DIALOGUE_RE.match(raw)
        if m and not m.group(1).strip().startswith("["):
            lines.append((m.group(1).strip(), m.group(2)))
        elif lines:
            speaker, prev = lines[-1]
            lines[-1] = (speaker, f"{prev} {raw.strip()}")
        else:
            raise ValueError(f"First dialogue line must look like 'Speaker: text', got: {raw!r}")
    return lines

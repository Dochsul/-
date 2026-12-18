"""Compare several original series concepts and pick the most promising.

Scores (1-5) are judgments written by the concept author (an LLM agent or a human) WITH a
rationale; this module weights them, and runs an automatic similarity check of titles and
character names against well-known franchises so nothing derivative is produced.
The similarity check is a first filter, not a trademark search: before publishing, search
the EUIPO / WIPO / USPTO trademark databases for the final names.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

WEIGHTS = {
    "educational_value": 0.25,
    "character_appeal": 0.20,
    "song_potential": 0.15,
    "international_potential": 0.15,
    "production_feasibility": 0.15,   # can the current models keep characters consistent?
    "originality": 0.10,
}

KNOWN = [
    # channels / brands
    "CoComelon", "Super Simple Songs", "Pinkfong", "Baby Shark", "BabyBus", "Little Baby Bum", "Bluey",
    "LooLoo Kids", "ChuChu TV", "Peppa Pig", "Paw Patrol", "Masha and the Bear", "Маша и Медведь",
    "Smeshariki", "Смешарики", "Fixiki", "Фиксики", "Hey Duggee", "Numberblocks", "Alphablocks",
    "Blippi", "Ms Rachel", "Vlad and Niki", "Kids Diana Show", "Like Nastya", "Morphle", "Robocar Poli",
    "Tayo", "Octonauts", "Pocoyo", "Teletubbies", "Sesame Street", "Barney", "Dora", "Bob the Builder",
    "Thomas", "Pip Ahoy", "Sarah and Duck", "Timmy Time", "Shaun the Sheep", "Lunta", "Lunty", "Лунтик",
    "Three Cats", "Три кота", "Kid-E-Cats", "Leo and Tig", "Booba", "Буба", "Tiny Love",
    # famous characters
    "JJ", "Bingo", "Chase", "Skye", "Elmo", "Cookie Monster", "Mickey", "Minnie", "Pikachu", "Totoro",
    "Hello Kitty", "Winnie", "Peppa", "Masha", "Маша", "Duggee", "Pocoyo", "Morphle", "Lunta", "Cheburashka", "Чебурашка", "Krosh", "Крош", "Nyusha", "Нюша",
]


def _norm(s: str) -> str:
    return re.sub(r"[^\w]", "", s.lower())


def similar_names(names: list[str], threshold: float = 0.8) -> list[tuple[str, str, float]]:
    hits = []
    for n in names:
        for k in KNOWN:
            a, b = _norm(n), _norm(k)
            if not a or not b:
                continue
            r = difflib.SequenceMatcher(None, a, b).ratio()
            if r >= threshold or (len(b) >= 4 and b in a):
                hits.append((n, k, round(r, 2)))
    return hits


def score(concept: dict) -> dict:
    s = concept["scores"]
    missing = [k for k in WEIGHTS if k not in s]
    if missing:
        raise ValueError(f"{concept.get('id')}: missing scores {missing}")
    total = sum(WEIGHTS[k] * float(s[k]["score"]) for k in WEIGHTS)
    names = list(concept["title"].values()) + [n for c in concept["characters"] for n in c["name"].values()]
    clashes = similar_names(names)
    if clashes:
        total -= 1.5  # derivative names are a hard problem: push the concept down
    return {"id": concept["id"], "age_band": concept["age_band"], "weighted_score": round(total, 2),
            "name_clashes": clashes}


def rank(paths: list[Path]) -> list[dict]:
    rows = [score(json.loads(Path(p).read_text(encoding="utf-8"))) for p in paths]
    return sorted(rows, key=lambda r: r["weighted_score"], reverse=True)

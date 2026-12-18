"""Age-safety and quality checks.

check_script(): before production — language level, pacing, duration, repetition of key
words, dangerous/scary themes, hidden advertising (YouTube kids quality principles list
"heavily promotional" content as low quality).
check_video(): after rendering — photosensitive flash screening, loudness, cut rate.

The flash check is a screening proxy based on the Epilepsy Foundation of America consensus
(Harding et al. 2005, Epilepsia, doi:10.1111/j.1528-1167.2005.31305.x: a hazard is >= 3
flashes per second over a large screen area). It is NOT a certified PSE test; for broadcast,
run a certified analyser.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .age import get_band
from .bible import Episode, Series, validate_episode_refs
from .formats import get_format

# Word stems. "danger" = never in kids content; "caution" = needs a human look.
# Word stems matched at word start; a trailing "$" means the exact word only
# (so "кровь$" does not flag "кровать", "feu$" does not flag "feuille", "die$" not "diet").
LEXICON = {
    "ru": {
        "danger": ["убить", "убий", "убив", "смерт", "умер$", "умерла$", "кровь$", "крови$", "кровью$",
                   "пистолет", "ружь", "оружи", "нож$", "ножом$", "ножи$", "бомб", "взорв", "драка$",
                   "драку$", "драться$", "дерутся$", "ударить$", "побить$", "спички$", "спичками$",
                   "зажигалк", "таблетки как конфеты", "прыгай из окна", "в розетку"],
        "caution": ["страшн", "ужас", "темнот", "призрак", "кричать$", "кричит$", "плачет$", "плакать$",
                    "дурак", "глуп", "огонь$", "пожар", "ножниц"],
    },
    "en": {
        "danger": ["kill", "dead$", "death", "die$", "died$", "dying$", "blood", "gun$", "guns$", "weapon",
                   "knife$", "knives$", "bomb", "explod", "fight$", "fighting$", "punch", "lighter$",
                   "pills like candy", "jump out the window", "power socket"],
        "caution": ["scary", "horror", "ghost", "monster", "scream", "stupid", "dumb", "fire$", "cry$",
                    "crying$", "cries$", "matches$"],
    },
    "fr": {
        "danger": ["tuer", "mort$", "morte$", "sang$", "pistolet", "arme$", "armes$", "couteau", "bombe",
                   "explos", "bagarre", "frapper$", "allumettes$", "briquet$", "prise électrique"],
        "caution": ["peur$", "effrayant", "fantôme", "monstre", "crier$", "idiot", "feu$", "pleure", "pleurer$"],
    },
}
BRANDS = ["coca-cola", "pepsi", "mcdonald", "kinder", "lego", "barbie", "nike", "adidas", "haribo",
          "nutella", "disney", "netflix", "nintendo", "playstation", "roblox", "minecraft", "fortnite"]

_SENT = re.compile(r"[^.!?…]+[.!?…]*")
_WORD = re.compile(r"[\w'-]+", re.UNICODE)


@dataclass
class Issue:
    level: str   # "error" | "warn"
    code: str
    message: str
    where: str = ""


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(i.level == "error" for i in self.issues)

    def add(self, level, code, message, where=""):
        self.issues.append(Issue(level, code, message, where))

    def to_dict(self) -> dict:
        return {"ok": self.ok, "metrics": self.metrics, "issues": [i.__dict__ for i in self.issues]}


def _all_text(ep: Episode) -> list[tuple[str, str]]:
    out = []
    for sc in ep.scenes:
        for i, ln in enumerate(sc.lines):
            out.append((f"{sc.id}/line{i + 1}", ln.text))
        if sc.song:
            out.append((f"{sc.id}/song", sc.song))
    return out


def _stem_hit(text: str, stems: list[str]) -> list[str]:
    low = " " + text.lower().replace("ё", "е") + " "
    hits = []
    for stem in stems:
        exact = stem.endswith("$")
        core = re.escape(stem.rstrip("$").lower().replace("ё", "е"))
        if re.search(r"(?<![\w])" + core + (r"(?![\w])" if exact else ""), low):
            hits.append(stem)
    return hits


def check_script(series: Series, ep: Episode) -> Report:
    rep = Report()
    band = get_band(series.age_band)
    fmt = get_format(ep.format)
    for p in validate_episode_refs(series, ep):
        rep.add("error", "refs", p)

    if not ep.learning_goal.strip():
        rep.add("error", "goal", "Every episode needs a learning goal.")

    dur = ep.duration_s
    rep.metrics["duration_s"] = dur
    if not fmt.min_s <= dur <= fmt.max_s:
        rep.add("error", "duration", f"{dur:.0f}s is outside format '{fmt.id}' ({fmt.min_s:.0f}-{fmt.max_s:.0f}s).")
    lo, hi = band.episode_minutes
    if not fmt.assembled and dur > hi * 60:
        rep.add("error", "duration_age", f"{dur / 60:.1f} min is too long for age {band.id} (max {hi} min).")

    shots = sum(max(sc.shots, 1) for sc in ep.scenes)
    cuts_per_min = (shots - 1) / (dur / 60) if dur else 0
    rep.metrics["cuts_per_minute"] = round(cuts_per_min, 1)
    if cuts_per_min > band.max_cuts_per_minute:
        rep.add("error", "pacing", f"{cuts_per_min:.1f} cuts/min exceeds {band.max_cuts_per_minute} for age {band.id}.")
    for sc in ep.scenes:
        avg_shot = sc.duration_s / max(sc.shots, 1)
        if avg_shot < band.min_shot_seconds:
            rep.add("error", "shot_length", f"shots average {avg_shot:.1f}s, minimum is {band.min_shot_seconds}s "
                                            f"for age {band.id}.", sc.id)
        for i, ln in enumerate(sc.lines):
            if not ln.text.strip():
                rep.add("error", "empty_line", "Empty dialogue line.", f"{sc.id}/line{i + 1}")

    lex = LEXICON.get(ep.language, LEXICON["en"])
    longest = 0
    for where, text in _all_text(ep):
        for sent in _SENT.findall(text):
            n = len(_WORD.findall(sent))
            longest = max(longest, n)
            if n > band.max_words_per_sentence:
                rep.add("warn", "sentence_length", f"{n} words (max {band.max_words_per_sentence} for age "
                                                   f"{band.id}): '{sent.strip()[:60]}'", where)
        for hit in _stem_hit(text, lex["danger"]):
            rep.add("error", "unsafe_theme", f"Unsafe for kids: '{hit}'", where)
        for hit in _stem_hit(text, lex["caution"]):
            rep.add("warn", "caution_theme", f"Check tone with a human: '{hit}'", where)
        for brand in BRANDS:
            if brand in text.lower():
                rep.add("error", "advertising", f"Brand mention '{brand}' - no hidden advertising.", where)
    rep.metrics["longest_sentence_words"] = longest

    corpus = " ".join(t for _, t in _all_text(ep)).lower().replace("ё", "е")
    counts = {}
    for kw in ep.key_words:
        stem = kw.lower().replace("ё", "е")
        stem = stem[: max(3, len(stem) - 2)] if len(stem) > 5 else stem  # tolerate inflection
        counts[kw] = len(re.findall(r"(?<![\w])" + re.escape(stem), corpus))
        if counts[kw] < band.key_word_min_repeats:
            rep.add("warn", "repetition", f"Key word '{kw}' appears {counts[kw]}x; aim for "
                                          f"{band.key_word_min_repeats}+ at age {band.id}.")
    rep.metrics["key_word_counts"] = counts
    return rep


# ---------------- video ----------------

def _ffprobe_frames_luma(path: Path) -> tuple[list[float], float]:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-f", "lavfi", "-i",
         f"movie={_escape(path)},scale=160:-2,signalstats",
         "-show_entries", "frame=pts_time:frame_tags=lavfi.signalstats.YAVG", "-of", "json"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr[-400:]}")
    frames = json.loads(proc.stdout).get("frames", [])
    luma = [float(f["tags"]["lavfi.signalstats.YAVG"]) for f in frames if "tags" in f]
    times = [float(f.get("pts_time", 0)) for f in frames]
    fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else 25.0
    return luma, fps


def _escape(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def count_flash_windows(luma: list[float], fps: float, delta: float = 20.0) -> tuple[int, float]:
    """A flash = a pair of opposing luminance changes of >= delta (0-255 mean luma).
    Returns (number of 1-second windows with more than 3 flashes, max flashes in any second)."""
    events = []
    last_dir, last_val = 0, luma[0] if luma else 0
    for i, v in enumerate(luma[1:], start=1):
        change = v - last_val
        if abs(change) >= delta:
            direction = 1 if change > 0 else -1
            if last_dir and direction != last_dir:
                events.append(i / fps)
            last_dir, last_val = direction, v
        elif (last_dir > 0 and v > last_val) or (last_dir < 0 and v < last_val):
            last_val = v  # follow the ramp so slow fades are not counted
    worst, bad = 0, 0
    j = 0
    for i, t in enumerate(events):
        while events[j] < t - 1.0:
            j += 1
        n = i - j + 1
        worst = max(worst, n)
        if n > 3:
            bad += 1
    return bad, float(worst)


def loudness(path: Path) -> dict:
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                           "-f", "null", "-"], capture_output=True, text=True)
    tail = proc.stderr[proc.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    tp = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    return {"integrated_lufs": float(i.group(1)) if i else None, "true_peak_dbfs": float(tp.group(1)) if tp else None}


def scene_cuts(path: Path, threshold: float = 10.0) -> int:
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf",
                           f"scale=320:-2,scdet=threshold={threshold}", "-an", "-f", "null", "-"],
                          capture_output=True, text=True)
    return len(re.findall(r"lavfi\.scd\.time", proc.stderr))


def check_video(path: str | Path, age_band: str) -> Report:
    path = Path(path)
    rep = Report()
    band = get_band(age_band)
    luma, fps = _ffprobe_frames_luma(path)
    duration = len(luma) / fps if fps else 0
    bad, worst = count_flash_windows(luma, fps)
    rep.metrics.update({"frames": len(luma), "fps": round(fps, 2), "duration_s": round(duration, 2),
                        "max_flashes_per_second": worst})
    if bad:
        rep.add("error", "flashing", f"{bad} one-second windows with more than 3 flashes (photosensitivity risk).")
    loud = loudness(path)
    rep.metrics.update(loud)
    if loud["integrated_lufs"] is None:
        rep.add("warn", "loudness", "No audio track measured.")
    else:
        if not -18.0 <= loud["integrated_lufs"] <= -13.0:
            rep.add("warn", "loudness", f"Integrated loudness {loud['integrated_lufs']} LUFS (target -16 ±2).")
        if loud["true_peak_dbfs"] is not None and loud["true_peak_dbfs"] > -1.0:
            rep.add("error", "true_peak", f"True peak {loud['true_peak_dbfs']} dBFS > -1 dBFS (clipping risk).")
    cuts = scene_cuts(path)
    cpm = cuts / (duration / 60) if duration else 0
    rep.metrics.update({"detected_cuts": cuts, "cuts_per_minute": round(cpm, 1)})
    if cpm > band.max_cuts_per_minute:
        rep.add("warn", "pacing", f"{cpm:.1f} cuts/min measured, guideline for age {band.id} is "
                                  f"{band.max_cuts_per_minute}.")
    return rep

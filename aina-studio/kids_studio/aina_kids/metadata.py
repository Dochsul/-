"""Publishing metadata (YouTube-ready JSON). Nothing is uploaded automatically.

- made_for_kids=True: required by YouTube/COPPA for content aimed at children
  (no personalised ads, comments off, lower revenue per view than general content).
- Transparency note on AI tools. YouTube's "altered or synthetic" label is required for
  realistic content; clearly animated content is generally exempt, but being transparent
  with parents is this studio's default. Check the current rule before publishing.
"""

from __future__ import annotations

from .age import get_band
from .animatic import Timeline
from .bible import Episode, Series

AI_NOTE = {
    "ru": "Мультфильм создан студией с использованием инструментов ИИ: сценарий, персонажи и музыка "
          "оригинальные и проверены человеком.",
    "en": "Animated with the help of AI tools; the story, characters and music are original and "
          "reviewed by a human.",
    "fr": "Animé avec l'aide d'outils d'IA ; l'histoire, les personnages et la musique sont originaux "
          "et vérifiés par un humain.",
}
LABELS = {
    "ru": ("Чему учит", "Ключевые слова", "Для родителей", "Главы"),
    "en": ("What it teaches", "Key words", "For parents", "Chapters"),
    "fr": ("Ce qu'on apprend", "Mots clés", "Pour les parents", "Chapitres"),
}


def _ts(t: float) -> str:
    t = int(t)
    return f"{t // 60}:{t % 60:02d}" if t < 3600 else f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}"


def build(series: Series, ep: Episode, tl: Timeline | None = None) -> dict:
    lang = ep.language
    band = get_band(series.age_band)
    goal_l, kw_l, parent_l, ch_l = LABELS.get(lang, LABELS["en"])
    series_title = series.title.get(lang, series.id)
    title = f"{ep.title} | {series_title}"[:100]
    parts = [series.logline.get(lang, ""), "",
             f"{goal_l}: {ep.learning_goal}", f"{kw_l}: {', '.join(ep.key_words)}", "",
             f"{parent_l}: {band.parent_note}"]
    if tl and len(tl.scenes) >= 3 and tl.duration_s >= 60:
        # YouTube chapters: first at 0:00, at least 3, each >= 10 s
        chapters = [s for s in tl.scenes if s["end"] - s["start"] >= 10]
        if len(chapters) >= 3:
            parts += ["", f"{ch_l}:"] + [f"{_ts(0 if i == 0 else s['start'])} {_scene_label(ep, s['id'])}"
                                          for i, s in enumerate(chapters)]
    parts += ["", AI_NOTE.get(lang, AI_NOTE["en"])]
    tags = list(dict.fromkeys([series_title, *ep.key_words, *series.learning_pillars, f"age {band.id}"]))
    return {
        "title": title,
        "description": "\n".join(parts).strip()[:5000],
        "tags": tags[:30],
        "default_language": lang,
        "made_for_kids": True,
        "self_declared_ai_assisted": True,
        "category": "Education",
        "age_band": band.id,
        "duration_s": tl.duration_s if tl else ep.duration_s,
    }


def _scene_label(ep: Episode, scene_id: str) -> str:
    for sc in ep.scenes:
        if sc.id == scene_id:
            return sc.setting[:60]
    return scene_id

"""Age bands: language, pacing and duration limits used to write AND to check episodes.

Evidence behind the pacing limits:
- Lillard & Peterson 2011 (RCT, Pediatrics, doi:10.1542/peds.2010-1919): 9 minutes of a
  fast-paced cartoon immediately impaired 4-year-olds' executive function vs an
  educational, slower cartoon. => minimum shot lengths and caps on cuts per minute.
- WHO 2019 guidelines for under-5s: no sedentary screen time under 2 years, at most
  1 hour/day for 2-4 years, "less is better". => short episodes for the youngest band and
  co-viewing guidance in descriptions; content for 1-3 is designed to be watched WITH a parent.
The numeric thresholds below are this studio's design heuristics derived from that evidence,
not values published in the studies.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgeBand:
    id: str
    label: str
    max_words_per_sentence: int
    max_new_words_per_episode: int
    min_shot_seconds: float
    max_cuts_per_minute: float
    episode_minutes: tuple[float, float]
    key_word_min_repeats: int       # repetition aids learning at this age
    speech_rate_factor: float       # multiplier for TTS speed (slower for little ones)
    music_bpm: tuple[int, int]
    themes: tuple[str, ...]
    parent_note: str


AGE_BANDS: dict[str, AgeBand] = {
    "1-3": AgeBand(
        id="1-3", label="1–3 years: first words, colours, shapes, animals, sounds",
        max_words_per_sentence=6, max_new_words_per_episode=5,
        min_shot_seconds=4.0, max_cuts_per_minute=8,
        episode_minutes=(0.25, 5), key_word_min_repeats=3, speech_rate_factor=0.85,
        music_bpm=(80, 110),
        themes=("first words", "colours", "shapes", "animals", "animal sounds", "body parts", "routines"),
        parent_note=("Made to be watched together with a parent. WHO advises no sedentary screen time "
                     "under 2 years and at most 1 hour a day for ages 2-4."),
    ),
    "3-5": AgeBand(
        id="3-5", label="3–5 years: songs, English, counting, emotions, everyday skills",
        max_words_per_sentence=10, max_new_words_per_episode=8,
        min_shot_seconds=2.5, max_cuts_per_minute=15,
        episode_minutes=(0.25, 12), key_word_min_repeats=2, speech_rate_factor=0.92,
        music_bpm=(90, 125),
        themes=("songs", "English words", "counting", "emotions", "sharing", "hygiene", "sleep", "food"),
        parent_note="WHO advises at most 1 hour of screen time a day for ages 2-4; watching together helps learning.",
    ),
    "5-8": AgeBand(
        id="5-8", label="5–8 years: adventures, logic, the world around us, science, languages",
        max_words_per_sentence=15, max_new_words_per_episode=12,
        min_shot_seconds=1.5, max_cuts_per_minute=25,
        episode_minutes=(0.25, 15), key_word_min_repeats=1, speech_rate_factor=1.0,
        music_bpm=(90, 140),
        themes=("adventure", "logic puzzles", "nature", "science", "space", "geography", "languages", "teamwork"),
        parent_note="Balance screen time with play, sleep and physical activity.",
    ),
}


def get_band(band_id: str) -> AgeBand:
    if band_id not in AGE_BANDS:
        raise ValueError(f"Unknown age band '{band_id}'. Use one of: {', '.join(AGE_BANDS)}")
    return AGE_BANDS[band_id]

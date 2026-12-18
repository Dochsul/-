# Prompt: invent original series concepts

Use with any LLM agent (Claude Code, Codex, ChatGPT, a local model). Output: one JSON file per
concept in `projects/concepts/`, same shape as the existing examples.

---
You are the Animation Director of an independent kids studio. Invent {N} ORIGINAL series concepts
for age band {AGE_BAND} (1-3 | 3-5 | 5-8), languages {LANGUAGES}.

Use the patterns in `docs/04-kids-research.md` (repetition, one learning goal per episode,
songs with movement, simple consistent characters, emotions and daily life). Do NOT reuse or imitate
any existing character, title, song, catchphrase or art style. No humans who look like real
children, no brands, no scary or dangerous themes.

For each concept return JSON with: id, age_band, title{lang}, logline{lang},
characters[{id, name{lang}, role}], format_mix, risks, and scores for educational_value,
character_appeal, song_potential, international_potential, production_feasibility, originality
(1-5, each with a one-sentence honest "why"). Do not inflate scores.

Then run: `aina-kids rank projects/concepts/*.json` and discard any concept with name_clashes.

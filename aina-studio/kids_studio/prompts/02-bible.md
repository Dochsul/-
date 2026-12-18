# Prompt: series bible for the chosen concept

---
Write `projects/<id>/series.json` for concept {ID} following `aina_kids/bible.py`:
- `style`: render, lighting (must say no flashing), palette (hex), camera (min shot length for the
  age band), negative prompt.
- each character: canonical `appearance` (≥ 40 chars, concrete shapes, colours, eyes), `proportions`,
  `outfit`, `colors` (hex), `personality`, `never`, a fixed `seed`, catchphrase per language, and
  `voice.design_prompt` describing an ORIGINAL synthetic voice ("an adult voice actor performing a
  cartoon …", never "a real child"). The same text is reused for every image and voice, which keeps the
  character consistent.
Validate: `python -c "from aina_kids.bible import load_series; load_series('projects/<id>/series.json')"`.

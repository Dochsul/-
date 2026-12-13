---
name: aina-ai-studio
description: Produce voiceovers with the user's own cloned voice and original kids' animated series (concepts, character bibles, age-safe scripts, character voices, animatics, YouTube metadata) using AINA AI STUDIO, a local open-source stack. Use when asked to voice a script, clone or manage the user's voice, clean up audio, create a kids' series or episode, or plan/extend AINA modules.
---

# AINA AI STUDIO — master skill

Works with Claude Code, Codex and ChatGPT agents: everything is a CLI + HTTP API.

## Ground rules (never break)
1. Only free/open models whose **weights** license allows the intended use. Check before installing.
2. No paid subscriptions, credits, cloud GPUs or paid APIs without the user's explicit approval.
3. Voice profiles are private: never upload them or the reference audio anywhere.
4. A voice profile needs recorded consent (own voice or explicit permission). The tool enforces this.
5. Never fake results. If a model cannot run, say so; do not substitute the eSpeak robot voice for the user's clone.
6. Medical content: only claims backed by citable sources (PubMed etc.); no invented studies.
7. Kids content: original characters only (never imitate existing ones), never clone a real child's
   voice, pass `aina-kids check` and `check-video` (flashes, pacing, loudness), no hidden ads,
   no mass-produced near-identical videos, no promises of views or income.

## Voice (module 1) — commands
```bash
cd aina-studio/voice_studio && . .venv/bin/activate
aina-voice hardware                                   # what this machine can run
aina-voice engines                                    # which engines are installed
aina-voice profile create --name Aina --audio rec.m4a --lang ru --ref-text "..." --i-consent
aina-voice say --profile <id> --engine chatterbox --lang ru --file script.txt --title reel_01
aina-voice dialogue --script ep1.txt --voices '{"Anna":{"engine":"qwen3","profile_id":"..."},"Leo":{...}}'
aina-voice batch --input scripts_folder/ --profile <id>
aina-voice enhance --input noisy.m4a
aina-voice serve                                      # web UI on http://127.0.0.1:7860
```
Text markup: `[pause 0.8]`, `[pause 500ms]`. Medical terms: edit `~/.aina-studio/dictionaries/<lang>.json`.
Outputs: `~/.aina-studio/outputs/<id>/` (WAV 48 kHz/24-bit, MP3 VBR, −16 LUFS).

## Kids Animation Studio — commands
```bash
cd aina-studio/kids_studio
aina-kids rank projects/concepts/*.json                  # compare original concepts
aina-kids check <series.json> <episode.json>             # age + safety check of the script
aina-kids produce <series.json> <episode.json> [--visuals dir] [--no-draft]
aina-kids check-video <file.mp4> --age 3-5
```
Write new concepts / bibles / episodes with `kids_studio/prompts/01-03`. Background: `docs/04-kids-research.md`.

## HTTP API (for agents)
`POST /api/tts {text, profile_id, engine, language, speed, emotion}` → `{job_id}`;
poll `GET /api/jobs/{id}`; download `GET /api/files/{gen_id}/{mp3|wav}`.
Also `/api/profiles`, `/api/dialogue`, `/api/batch`, `/api/enhance`, `/api/history`, `/api/engines`, `/api/hardware`.
Auth: `Authorization: Bearer $AINA_TOKEN` when the token is set.

## Adding a model
Subclass `aina_voice.engines.base.TTSEngine` (fill `info` with real licenses), register in
`engines/__init__.py`, add a test. See AGENTS.md for roles.

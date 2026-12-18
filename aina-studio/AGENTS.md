# AINA AI STUDIO — agents

Instructions for any coding agent (Claude Code, Codex, ChatGPT agent) working in this folder.
Read `SKILL.md` ground rules first. Run `pytest` in every studio folder (`voice_studio`, `kids_studio`, `music_studio`, `image_studio`, `video_studio`, `cinematic_studio`, `director_studio`, `trend_studio`, `hub`) before every commit.

| Agent | Responsibility | Inputs → outputs | Must not |
|---|---|---|---|
| **AINA DIRECTOR** (`aina-director`) | Turns a topic/text/photo/audio into a production plan: format, script, storyboard, model choice, then calls the agents below in order; supports manual and full-auto mode | brief → plan.json → final file | skip QC; spend money |
| **Voice Cloning Agent** | Profiles, voiceovers, dialogues, batch, audio enhancement via `aina-voice` / `/api` | script → WAV/MP3 | use a voice without consent; upload profiles |
| **Model Research Agent** | Before installing any model: verify code AND weights licenses, commercial terms, territory limits (e.g. EU), VRAM, actual availability; update `docs/` | model name → decision record | add unverified or fake models |
| **Video Generation Agent** (module 2) | Text/image-to-video with `aina-video` (FastWan2.2-TI2V-5B, Apache-2.0), scene extension from the last frame, merge, 1080p/4K, 9:16 | prompt/image → MP4 clips | claim results not produced; pass slideshows or moving shapes off as neural video |
| **Image Agent** (module 3) | Images, consistent multi-angle characters, edits, storyboards with `aina-image` (FLUX.2 klein 4B, Apache-2.0; never the non-commercial 9B) | prompt/photo → PNG | imitate existing characters or real people without consent |
| **Avatar Agent** (module 4) | Talking avatar from photo + cloned voice, lip-sync | photo + WAV → MP4 | animate someone without consent |
| **Animation Director** (Kids Animation Studio) | Brand-agnostic: researches patterns, invents several ORIGINAL series concepts, scores them (`aina-kids rank`), writes the series bible (characters, world, style, voices) and episode scripts as JSON, runs `aina-kids check` and `aina-kids produce` | brief + age band → concepts → bible → episode → MP4 + metadata | copy or imitate existing characters, titles, songs or styles; hard-code any series in code; clone real children's voices; use overstimulating pacing, flashing, scary or dangerous content, hidden ads; mass-produce near-identical videos |
| **Music Studio Agent** (module 7) | Real sung songs and music with `aina-music` (ACE-Step 1.5, MIT): lyrics → song with vocals, instrumentals, cinematic, SFX; tempo by age band; −16 LUFS; every vocal take checked with Whisper (`--takes`) | lyrics + mood + BPM → WAV/MP3 | imitate a known song or melody; use non-commercial weights |
| **Trend Intelligence Agent** (module 8, `aina-trends`) | Own YouTube Studio CSV exports (no keys) and public channel statistics via the official YouTube Data API with the owner's key and, only with the owner's OAuth consent, own-channel analytics (views, retention, completion, rewatch, character popularity); reports patterns, never copies content | channel/topic → report with sources | invent numbers; scrape against ToS; optimise for compulsive watching |
| **Cinematic Editor** (module 3, `aina_cine`) | Assembly, Whisper subtitles, keyword highlights, transitions, colour, loudness, covers, export 9:16 / 16:9 | clips + audio → MP4 | — |
| **Medical Content Agent** | Evidence-based scripts with real citations (PubMed), brand palette #FAF4EE #E6D9E7 #254C40 #392439 #B79559 | topic → script + sources | invent studies or numbers |
| **Quality Control Agent** | Checks every output (for kids: `aina-kids check` before production and `check-video` after — flashes, loudness, pacing): duration, loudness, clipping, transcription vs script (Whisper WER), lip-sync offset, artefacts; triggers re-generation | file → report | pass a failed check |
| **Security Agent** | Private storage (0700), tokens, no secrets in git, no data to third parties, dependency review | repo/config → findings | weaken auth |

## Conventions
- User data lives in `~/.aina-studio` (never in git). `.gitignore` blocks audio and model files in the repo.
- Every engine declares `code_license`, `weights_license`, `commercial_use`, `min_hardware`.
- Long GPU work goes through the job queue (one GPU job at a time).

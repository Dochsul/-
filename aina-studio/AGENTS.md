# AINA AI STUDIO — agents

Instructions for any coding agent (Claude Code, Codex, ChatGPT agent) working in this folder.
Read `SKILL.md` ground rules first. Run `pytest` in `voice_studio/` before every commit.

| Agent | Responsibility | Inputs → outputs | Must not |
|---|---|---|---|
| **AINA DIRECTOR** | Turns a topic/text/photo/audio into a production plan: format, script, storyboard, model choice, then calls the agents below in order; supports manual and full-auto mode | brief → plan.json → final file | skip QC; spend money |
| **Voice Cloning Agent** | Profiles, voiceovers, dialogues, batch, audio enhancement via `aina-voice` / `/api` | script → WAV/MP3 | use a voice without consent; upload profiles |
| **Model Research Agent** | Before installing any model: verify code AND weights licenses, commercial terms, territory limits (e.g. EU), VRAM, actual availability; update `docs/` | model name → decision record | add unverified or fake models |
| **Video Generation Agent** (module 2) | Text/image-to-video via ComfyUI workflows (Wan2.2, LTX) | prompt/image → MP4 clips | claim results not produced |
| **Avatar Agent** (module 4) | Talking avatar from photo + cloned voice, lip-sync | photo + WAV → MP4 | animate someone without consent |
| **Animation Director** (module 5) | Mimo & Bobo: character bible, consistent looks, scenes, songs, episodes | episode brief → scenes → episode | use copyrighted characters |
| **Cinematic Editor** (module 3) | Assembly, Whisper subtitles, keyword highlights, transitions, colour, loudness, covers, export 9:16 / 16:9 | clips + audio → MP4 | — |
| **Medical Content Agent** | Evidence-based scripts with real citations (PubMed), brand palette #FAF4EE #E6D9E7 #254C40 #392439 #B79559 | topic → script + sources | invent studies or numbers |
| **Quality Control Agent** | Checks every output: duration, loudness, clipping, transcription vs script (Whisper WER), lip-sync offset, artefacts; triggers re-generation | file → report | pass a failed check |
| **Security Agent** | Private storage (0700), tokens, no secrets in git, no data to third parties, dependency review | repo/config → findings | weaken auth |

## Conventions
- User data lives in `~/.aina-studio` (never in git). `.gitignore` blocks audio and model files in the repo.
- Every engine declares `code_license`, `weights_license`, `commercial_use`, `min_hardware`.
- Long GPU work goes through the job queue (one GPU job at a time).

"""Command line.  python -m aina_voice.cli --help"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import hardware
from .config import load_settings
from .engines import SynthParams, list_engines
from .pipeline import Studio, VoiceSpec, load_batch_file
from .profiles import CONSENT_STATEMENT


def _params(a) -> SynthParams:
    return SynthParams(language=a.lang, speed=a.speed, emotion=a.emotion, seed=a.seed)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aina-voice", description="AINA VOICE STUDIO")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("hardware", help="detect hardware and recommend models")
    sub.add_parser("engines", help="list TTS engines and their availability")
    sub.add_parser("serve", help="start web UI + API")

    pr = sub.add_parser("profile", help="manage voice profiles")
    prs = pr.add_subparsers(dest="action", required=True)
    pc = prs.add_parser("create")
    pc.add_argument("--name", required=True)
    pc.add_argument("--audio", required=True, help="reference recording (wav/mp3/m4a), 10-30 s ideal")
    pc.add_argument("--lang", default="ru")
    pc.add_argument("--ref-text", default=None, help="exact transcript of the recording (improves Qwen3)")
    pc.add_argument("--no-denoise", action="store_true")
    pc.add_argument("--i-consent", action="store_true", help=CONSENT_STATEMENT)
    prs.add_parser("list")
    pd = prs.add_parser("delete")
    pd.add_argument("id")

    def gen_args(sp):
        sp.add_argument("--engine", default=None, help="chatterbox | qwen3 | espeak")
        sp.add_argument("--profile", default=None, help="voice profile id")
        sp.add_argument("--lang", default="ru", choices=["ru", "fr", "en"])
        sp.add_argument("--speed", type=float, default=1.0)
        sp.add_argument("--emotion", type=float, default=0.5)
        sp.add_argument("--seed", type=int, default=None)
        sp.add_argument("--formats", default="wav,mp3")

    ps = sub.add_parser("say", help="generate a voiceover")
    gen_args(ps)
    ps.add_argument("--text")
    ps.add_argument("--file")
    ps.add_argument("--title", default="voiceover")

    pdl = sub.add_parser("dialogue", help="multi-voice dialogue from 'Speaker: text' script")
    gen_args(pdl)
    pdl.add_argument("--script", required=True)
    pdl.add_argument("--voices", required=True,
                     help='JSON: {"Anna": {"engine": "chatterbox", "profile_id": "..."}, ...}')
    pdl.add_argument("--title", default="dialogue")

    pb = sub.add_parser("batch", help="voice many scripts: folder of .txt or JSON list")
    gen_args(pb)
    pb.add_argument("--input", required=True)

    pe = sub.add_parser("enhance", help="denoise + normalise an audio file")
    pe.add_argument("--input", required=True)
    pe.add_argument("--no-denoise", action="store_true")
    pe.add_argument("--formats", default="wav,mp3")

    a = p.parse_args(argv)
    settings = load_settings()

    if a.cmd == "hardware":
        print(json.dumps(hardware.detect(settings.data_dir), indent=2, ensure_ascii=False))
        return 0
    if a.cmd == "engines":
        for e in list_engines():
            mark = "OK " if e.available else "-- "
            print(f"{mark}{e.id:11} cloning={'yes' if e.voice_cloning else 'no ':3}  "
                  f"license={e.weights_license:10} {e.status}")
        return 0
    if a.cmd == "serve":
        from .api import serve
        serve()
        return 0

    studio = Studio(settings)
    if a.cmd == "profile":
        if a.action == "create":
            if not a.i_consent:
                print("Refused: add --i-consent to confirm:\n  " + CONSENT_STATEMENT, file=sys.stderr)
                return 2
            prof = studio.profiles.create(a.name, a.audio, consent=True, language=a.lang,
                                          ref_text=a.ref_text, denoise=not a.no_denoise)
            print(json.dumps(asdict(prof), indent=2, ensure_ascii=False))
        elif a.action == "list":
            for prof in studio.profiles.list():
                print(f"{prof.id:32} {prof.name:20} {prof.language} {prof.reference_seconds:6.1f}s")
        elif a.action == "delete":
            studio.profiles.delete(a.id)
            print("deleted", a.id)
        return 0

    formats = tuple(f.strip() for f in a.formats.split(",") if f.strip())
    if a.cmd == "enhance":
        r = studio.enhance(a.input, formats, denoise=not a.no_denoise, title=Path(a.input).stem + "_enhanced")
        print(json.dumps(asdict(r), indent=2, ensure_ascii=False))
        return 0

    voice = VoiceSpec(engine=a.engine, profile_id=a.profile)
    if a.cmd == "say":
        text = Path(a.file).read_text(encoding="utf-8") if a.file else a.text
        if not text:
            print("Give --text or --file", file=sys.stderr)
            return 2
        r = studio.tts(text, voice, _params(a), formats, a.title)
        print(json.dumps(asdict(r), indent=2, ensure_ascii=False))
    elif a.cmd == "dialogue":
        voices = {k: VoiceSpec(**v) for k, v in json.loads(a.voices).items()}
        r = studio.dialogue(Path(a.script).read_text(encoding="utf-8"), voices, _params(a), formats, a.title)
        print(json.dumps(asdict(r), indent=2, ensure_ascii=False))
    elif a.cmd == "batch":
        results = studio.batch(load_batch_file(Path(a.input)), voice, _params(a), formats)
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0 if all(r["status"] == "done" for r in results) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""aina-music: original songs, kids songs, instrumentals, cinematic scores, sound effects."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .presets import KINDS, VOICES, MusicRequest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aina-music")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    g = sub.add_parser("make", help="generate one track")
    g.add_argument("--kind", default="song", choices=list(KINDS))
    g.add_argument("--description", default="")
    g.add_argument("--lyrics", help="text or @file with ORIGINAL lyrics")
    g.add_argument("--lang", default="en", choices=["ru", "en", "fr"])
    g.add_argument("--voice", default="female", choices=list(VOICES))
    g.add_argument("--genre", default="")
    g.add_argument("--mood", default="")
    g.add_argument("--bpm", type=int)
    g.add_argument("--duration", type=float)
    g.add_argument("--key", default="")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--title", default="")
    g.add_argument("--takes", type=int, default=1,
                   help="vocal songs: up to N takes, each checked with Whisper; the most intelligible is kept")
    m = sub.add_parser("mux", help="put music under a video (ducks under the voice)")
    m.add_argument("video")
    m.add_argument("music")
    m.add_argument("out")
    m.add_argument("--music-db", type=float, default=-14.0)
    a = p.parse_args(argv)

    if a.cmd == "check":
        from .studio import check
        ok, msg = check()
        print(msg)
        return 0 if ok else 1
    if a.cmd == "mux":
        from .studio import mux_with_video
        print(mux_with_video(a.video, a.music, a.out, a.music_db))
        return 0
    lyrics = a.lyrics or ""
    if lyrics.startswith("@"):
        lyrics = Path(lyrics[1:]).read_text(encoding="utf-8")
    req = MusicRequest(kind=a.kind, description=a.description, lyrics=lyrics, language=a.lang, voice=a.voice,
                       genre=a.genre, mood=a.mood, bpm=a.bpm, duration=a.duration, key=a.key, seed=a.seed)
    from .studio import MusicStudio
    try:
        meta = MusicStudio().generate(req, title=a.title, takes=a.takes)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

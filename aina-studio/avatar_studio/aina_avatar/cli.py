from __future__ import annotations

import argparse
import json
import sys

from .studio import AvatarStudio, check


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aina-avatar")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    s = sub.add_parser("lipsync", help="re-draw the mouth of a video or photo to match the audio")
    s.add_argument("source")
    s.add_argument("audio")
    t = sub.add_parser("talk", help="photo -> natural motion (Wan) -> lip-sync")
    t.add_argument("photo")
    t.add_argument("audio")
    t.add_argument("--no-motion", action="store_true")
    t.add_argument("--seconds", type=float, default=3.0)
    a = ap.parse_args(argv)
    if a.cmd == "check":
        ok, msg = check()
        print(msg)
        return 0 if ok else 1
    st = AvatarStudio()
    res = st.lipsync(a.source, a.audio) if a.cmd == "lipsync" else \
        st.talking(a.photo, a.audio, motion=not a.no_motion, motion_seconds=a.seconds)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

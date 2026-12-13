"""aina-video: check | make | extend | merge | upscale | reframe"""

from __future__ import annotations

import argparse
import json
import sys

from . import studio


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aina-video", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    m = sub.add_parser("make", help="text->video, or image->video with --image")
    m.add_argument("prompt")
    m.add_argument("--image", help="first frame (e.g. a character from aina-image)")
    m.add_argument("--size", default="16:9_draft", choices=sorted(studio.SIZES))
    m.add_argument("--seconds", type=float, default=2.0)
    m.add_argument("--seed", type=int, default=0)
    e = sub.add_parser("extend", help="continue a clip from its last frame")
    e.add_argument("clip")
    e.add_argument("prompt")
    e.add_argument("--size", default="16:9_draft", choices=sorted(studio.SIZES))
    e.add_argument("--seconds", type=float, default=2.0)
    e.add_argument("--seed", type=int, default=0)
    j = sub.add_parser("merge", help="join scenes")
    j.add_argument("out")
    j.add_argument("clips", nargs="+")
    j.add_argument("--xfade", type=float, default=0.0)
    u = sub.add_parser("upscale", help="to 1080p / 4k (adds pixels, not detail)")
    u.add_argument("video")
    u.add_argument("out")
    u.add_argument("--target", default="1080p", choices=["720p", "1080p", "4k"])
    r = sub.add_parser("reframe", help="crop to another aspect, e.g. 9:16 for Shorts/Reels")
    r.add_argument("video")
    r.add_argument("out")
    r.add_argument("--aspect", default="9:16")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        ok, msg = studio.check()
        print(msg)
        return 0 if ok else 1
    if a.cmd in ("make", "extend"):
        real = sys.stdout
        sys.stdout = sys.stderr
        try:
            vs = studio.VideoStudio()
            if a.cmd == "make":
                meta = vs.generate(a.prompt, image=a.image, size=a.size, seconds=a.seconds, seed=a.seed)
            else:
                meta = vs.extend(a.clip, a.prompt, size=a.size, seconds=a.seconds, seed=a.seed)
        finally:
            sys.stdout = real
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "merge":
        print(studio.concat(a.clips, a.out, xfade=a.xfade))
    elif a.cmd == "upscale":
        print(studio.resize(a.video, a.out, a.target))
    elif a.cmd == "reframe":
        print(studio.reframe(a.video, a.out, a.aspect))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

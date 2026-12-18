"""aina-image: generate, character sheets, edit, storyboard, upscale."""

from __future__ import annotations

import argparse
import json

from .studio import SIZES, STYLES


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="aina-image")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    g = sub.add_parser("make")
    g.add_argument("prompt")
    g.add_argument("--style", default="cgi_family", choices=list(STYLES))
    g.add_argument("--size", default="1:1", choices=list(SIZES))
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("-n", type=int, default=1)
    g.add_argument("--ref", action="append", default=[])
    c = sub.add_parser("character")
    c.add_argument("description")
    c.add_argument("--style", default="cgi_family", choices=list(STYLES))
    c.add_argument("--seed", type=int, default=0)
    e = sub.add_parser("edit")
    e.add_argument("image")
    e.add_argument("instruction")
    e.add_argument("--style", default="cgi_family", choices=list(STYLES))
    s = sub.add_parser("storyboard")
    s.add_argument("shots", nargs="+")
    s.add_argument("--ref", action="append", default=[])
    u = sub.add_parser("upscale")
    u.add_argument("image")
    u.add_argument("--factor", type=int, default=2)
    a = p.parse_args(argv)
    from . import studio
    if a.cmd == "check":
        ok, msg = studio.check()
        print(msg)
        return 0 if ok else 1
    st = studio.ImageStudio()
    if a.cmd == "make":
        r = st.generate(a.prompt, a.style, a.size, a.seed, a.n, a.ref)
    elif a.cmd == "character":
        r = st.character_sheet(a.description, a.style, a.seed)
    elif a.cmd == "edit":
        r = st.edit(a.image, a.instruction, a.style)
    elif a.cmd == "storyboard":
        r = st.storyboard(a.shots, references=a.ref)
    else:
        r = st.upscale(a.image, a.factor)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

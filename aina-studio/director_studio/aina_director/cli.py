from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .director import STAGES, Director, Plan, draft_plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aina-director", description="One brief -> finished MP4 (local, free models)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="draft plan.json from a brief (edit it before running)")
    p.add_argument("folder")
    p.add_argument("brief", help="text, or @file.txt")
    p.add_argument("--title", default="")
    p.add_argument("--lang", default="ru", choices=["ru", "en", "fr"])
    p.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"])
    p.add_argument("--style", default="cinematic", choices=["cinematic", "cgi", "photo"])
    p.add_argument("--voice-profile", help="private Voice Studio profile id")
    p.add_argument("--scenes", type=int, default=8)
    r = sub.add_parser("run", help="run missing stages")
    r.add_argument("folder")
    r.add_argument("--mode", default="auto", choices=["auto", "manual"])
    r.add_argument("--until", choices=STAGES)
    s = sub.add_parser("status")
    s.add_argument("folder")
    a = ap.parse_args(argv)
    folder = Path(a.folder)
    if a.cmd == "plan":
        brief = Path(a.brief[1:]).read_text(encoding="utf-8") if a.brief.startswith("@") else a.brief
        plan = draft_plan(brief, a.title, a.lang, a.aspect, a.style, a.scenes, a.voice_profile)
        print(plan.save(folder))
    elif a.cmd == "run":
        print(json.dumps(Director(folder).run(a.mode, a.until), ensure_ascii=False, indent=2))
    else:
        Plan.load(folder)
        print(json.dumps(Director(folder).status(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

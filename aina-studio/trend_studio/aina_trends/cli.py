from __future__ import annotations

import argparse
import json
import sys

from .trends import fetch_public, load_studio_csv, report, to_markdown


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aina-trends")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("channel", help="your own YouTube Studio CSV export")
    c.add_argument("csv")
    p = sub.add_parser("public", help="public statistics via YouTube Data API (your AINA_YOUTUBE_API_KEY)")
    p.add_argument("query")
    p.add_argument("--region", default="RU")
    p.add_argument("--lang", default="ru")
    for x in (c, p):
        x.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "channel":
        rep = report(load_studio_csv(a.csv), f"мой канал ({a.csv})")
    else:
        try:
            rep = report(fetch_public(a.query, region=a.region, lang=a.lang), f"YouTube: «{a.query}»")
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 2
    print(json.dumps(rep, ensure_ascii=False, indent=2) if a.json else to_markdown(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""aina-kids: command line for the Kids Animation Studio."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import safety
from .age import AGE_BANDS
from .bible import load_episode, load_series, validate_episode_refs
from .concepts import rank
from .formats import FORMATS


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aina-kids", description="AINA Kids Animation Studio")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bands", help="age bands and their limits")
    sub.add_parser("formats", help="output formats")
    pr = sub.add_parser("rank", help="rank concept JSON files")
    pr.add_argument("concepts", nargs="+")
    pc = sub.add_parser("check", help="validate a series bible and an episode script")
    pc.add_argument("series")
    pc.add_argument("episode")
    pv = sub.add_parser("check-video", help="flash / loudness / pacing check of an MP4")
    pv.add_argument("video")
    pv.add_argument("--age", required=True, choices=list(AGE_BANDS))
    pp = sub.add_parser("produce", help="script check -> voices -> animatic MP4 -> video check -> metadata")
    pp.add_argument("series")
    pp.add_argument("episode")
    pp.add_argument("--visuals", help="folder with <scene_id>.png generated scene images")
    pp.add_argument("--out", help="output root (default ~/.aina-studio/kids)")
    pp.add_argument("--no-draft", action="store_true", help="fail instead of using draft robot voices")
    a = p.parse_args(argv)

    if a.cmd == "bands":
        for b in AGE_BANDS.values():
            print(f"{b.id:4} {b.label}\n     sentence<={b.max_words_per_sentence} words, shot>={b.min_shot_seconds}s, "
                  f"cuts<={b.max_cuts_per_minute}/min, episode<={b.episode_minutes[1]} min")
        return 0
    if a.cmd == "formats":
        for f in FORMATS.values():
            print(f"{f.id:12} {f.aspect:5} {f.min_s:>5.0f}-{f.max_s:<5.0f}s {f.label}")
        return 0
    if a.cmd == "rank":
        print(json.dumps(rank([Path(x) for x in a.concepts]), ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "check":
        s, e = load_series(a.series), load_episode(a.episode)
        rep = safety.check_script(s, e)
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        return 0 if rep.ok else 1
    if a.cmd == "check-video":
        rep = safety.check_video(a.video, a.age)
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        return 0 if rep.ok else 1
    if a.cmd == "produce":
        from .produce import produce
        s, e = load_series(a.series), load_episode(a.episode)
        problems = validate_episode_refs(s, e)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 2
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):  # model libraries print banners to stdout
            rep = produce(s, e, bible_path=Path(a.series), out_root=Path(a.out) if a.out else None,
                          visuals_dir=Path(a.visuals) if a.visuals else None, allow_draft=not a.no_draft)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["status"].startswith("animatic_ready") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Production orchestrator for one episode (stages run in order, each with a gate).

1 validate bible + script refs   2 script safety & age check (stop on errors)
3 character voices               4 animatic (or final cut when scene visuals exist)
5 video safety check (flashes, loudness, pacing)   6 metadata   7 report

Stages that need modules not yet built (image/video generation, lip-sync, music) are listed
in the report as "pending" instead of being faked.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from aina_voice.config import load_settings
from aina_voice.pipeline import Studio

from . import animatic, metadata, safety, songs
from .bible import Episode, Series, save

PENDING = {
    "image_video_generation": "module 2 (Wan2.2 / LTX-Video + FLUX.1 schnell, GPU) - scene cards used instead",
    "lip_sync": "module 4 (MuseTalk) - not yet",
}


def produce(series: Series, ep: Episode, bible_path: Path | None = None, out_root: Path | None = None,
            visuals_dir: Path | None = None, allow_draft: bool = True, studio: Studio | None = None,
            sing_songs: bool = True) -> dict:
    studio = studio or Studio(load_settings())
    out_root = out_root or (studio.settings.data_dir / "kids")
    out_dir = out_root / series.id / f"ep{ep.number:03d}_{ep.language}"
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {"series": series.id, "episode": ep.number, "language": ep.language, "out_dir": str(out_dir)}

    script_rep = safety.check_script(series, ep)
    report["script_check"] = script_rep.to_dict()
    if not script_rep.ok:
        report["status"] = "blocked_by_script_check"
        _write(out_dir, report)
        return report

    song_cache = (visuals_dir / "songs") if visuals_dir else None
    singer = songs.make_singer(series, cache_dir=song_cache) if sing_songs and any(sc.song for sc in ep.scenes) else None
    mp4, tl = animatic.render(series, ep, studio, out_dir, visuals_dir=visuals_dir, allow_draft=allow_draft,
                              sing=singer)
    report["video"] = str(mp4)
    report["timeline"] = {"duration_s": tl.duration_s, "scenes": tl.scenes}
    report["draft_voices"] = tl.draft_voices
    report["song_placeholders"] = tl.song_placeholders
    report["songs"] = tl.songs
    if bible_path is not None:
        save(series, bible_path)  # persist newly designed voice profile ids for later episodes

    video_rep = safety.check_video(mp4, series.age_band)
    report["video_check"] = video_rep.to_dict()

    meta = metadata.build(series, ep, tl)
    (out_dir / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    report["metadata"] = str(out_dir / "metadata.json")
    pending = dict(PENDING)
    if tl.animated_scenes and len(tl.animated_scenes) == len(ep.scenes):
        pending.pop("image_video_generation")
    elif tl.animated_scenes:
        pending["image_video_generation"] = (f"animated: {', '.join(tl.animated_scenes)}; "
                                             "other scenes use scene cards")
    if tl.song_placeholders:
        pending["music_and_melodies"] = "Music Studio not installed - lyrics were spoken (marked placeholder)"
    report["pending_stages"] = pending
    report["status"] = "animatic_ready" if video_rep.ok else "video_check_failed"
    if tl.draft_voices:
        report["status"] += "_draft_voices"
    _write(out_dir, report)
    return report


def _write(out_dir: Path, report: dict) -> None:
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=asdict),
                                         encoding="utf-8")

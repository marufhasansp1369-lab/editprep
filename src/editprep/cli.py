"""Command line interface for EditPrep."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .core import EditPrepError, analyze, format_hms
from .reports import to_chapters, to_csv_cutlist, to_edl, to_json, to_markdown


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="editprep",
        description=(
            "Prepare raw footage for editing: find silence, measure loudness, "
            "and export a report plus cut list. Runs locally with ffmpeg."
        ),
    )
    parser.add_argument("--version", action="version", version=f"editprep {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    analyze_parser = sub.add_parser(
        "analyze", help="Analyze one video or audio file"
    )
    analyze_parser.add_argument("input", help="Path to the media file")
    analyze_parser.add_argument(
        "-o", "--outdir", default="editprep-output",
        help="Output folder (default: editprep-output)",
    )
    analyze_parser.add_argument(
        "--threshold", type=float, default=-35.0,
        help="Silence threshold in dB (default: -35)",
    )
    analyze_parser.add_argument(
        "--min-silence", type=float, default=0.6,
        help="Minimum silence length in seconds (default: 0.6)",
    )
    analyze_parser.add_argument(
        "--padding", type=float, default=0.15,
        help="Seconds of padding kept around speech (default: 0.15)",
    )
    analyze_parser.add_argument(
        "--chapter-every", type=float, default=300.0,
        help="Chapter template interval in seconds (default: 300)",
    )
    analyze_parser.add_argument(
        "--no-loudness", action="store_true",
        help="Skip the loudness measurement pass",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "analyze":
        try:
            analysis = analyze(
                Path(args.input),
                threshold_db=args.threshold,
                min_silence=args.min_silence,
                padding=args.padding,
                loudness=not args.no_loudness,
            )
        except EditPrepError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        outdir = Path(args.outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        stem = Path(args.input).stem
        outputs = {
            f"{stem}.editprep.json": to_json(analysis),
            f"{stem}.report.md": to_markdown(analysis),
            f"{stem}.cutlist.csv": to_csv_cutlist(analysis),
            f"{stem}.edl": to_edl(analysis),
            f"{stem}.chapters.txt": to_chapters(analysis, args.chapter_every),
        }
        for name, content in outputs.items():
            (outdir / name).write_text(content, encoding="utf-8")
        print(f"Duration: {format_hms(analysis.duration)}")
        print(
            f"Silence: {analysis.silence_total:.1f}s in "
            f"{len(analysis.silence_segments)} segment(s); "
            f"keep {analysis.keep_total:.1f}s"
        )
        if analysis.loudness:
            print(
                f"Loudness: {analysis.loudness.get('integrated_lufs')} LUFS, "
                f"true peak {analysis.loudness.get('true_peak_dbtp')} dBTP"
            )
        print(f"Wrote {len(outputs)} files to {outdir}/")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

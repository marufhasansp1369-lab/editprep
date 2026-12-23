"""Report writers: JSON, Markdown, CSV cut list, EDL-like list, chapters."""

from __future__ import annotations

import csv
import io
import json

from .core import Analysis, format_hms, format_timestamp


def to_json(analysis: Analysis) -> str:
    return json.dumps(analysis.to_dict(), indent=2) + "\n"


def to_markdown(analysis: Analysis) -> str:
    data = analysis.to_dict()
    lines = [
        "# EditPrep report",
        "",
        f"- **Source:** `{analysis.source}`",
        f"- **Duration:** {format_hms(analysis.duration)} "
        f"({analysis.duration:.1f} seconds)",
        f"- **Format:** {analysis.format_name or 'unknown'}",
        f"- **Silence found:** {analysis.silence_total:.1f}s "
        f"({data['totals']['silence_percent']}%) in "
        f"{len(analysis.silence_segments)} segment(s)",
        f"- **Keep after trimming silence:** {analysis.keep_total:.1f}s "
        f"in {len(analysis.keep_segments)} segment(s)",
        "",
        "## Streams",
        "",
        "| # | Type | Codec | Details |",
        "|---|------|-------|---------|",
    ]
    for stream in analysis.streams:
        if stream["type"] == "video":
            details = f"{stream['width']}x{stream['height']}"
        elif stream["type"] == "audio":
            details = f"{stream['sample_rate']} Hz, {stream['channels']} channel(s)"
        else:
            details = ""
        lines.append(
            f"| {stream['index']} | {stream['type']} | {stream['codec']} | {details} |"
        )
    if analysis.loudness:
        lines += [
            "",
            "## Loudness",
            "",
            f"- Integrated: **{analysis.loudness.get('integrated_lufs')} LUFS**",
            f"- True peak: **{analysis.loudness.get('true_peak_dbtp')} dBTP**",
            f"- Loudness range: {analysis.loudness.get('loudness_range_lu')} LU",
            "",
            "YouTube normalizes playback to about -14 LUFS. "
            "If this file is much quieter, raise it in your editor; "
            "if it is much louder, it will be turned down.",
        ]
    lines += [
        "",
        "## Silence segments (candidates to cut)",
        "",
        "| # | Start | End | Length |",
        "|---|-------|-----|--------|",
    ]
    for i, seg in enumerate(analysis.silence_segments, 1):
        lines.append(
            f"| {i} | {format_hms(seg.start)} | {format_hms(seg.end)} "
            f"| {seg.duration:.2f}s |"
        )
    if not analysis.silence_segments:
        lines.append("| - | none found | | |")
    lines += [
        "",
        "## Keep segments",
        "",
        "| # | Start | End | Length |",
        "|---|-------|-----|--------|",
    ]
    for i, seg in enumerate(analysis.keep_segments, 1):
        lines.append(
            f"| {i} | {format_hms(seg.start)} | {format_hms(seg.end)} "
            f"| {seg.duration:.2f}s |"
        )
    lines += [
        "",
        f"Settings: silence below {analysis.silence_threshold_db} dB "
        f"for at least {analysis.min_silence}s. "
        "Always listen before cutting; quiet speech can look like silence.",
        "",
    ]
    return "\n".join(lines)


def to_csv_cutlist(analysis: Analysis) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["segment", "action", "start_seconds", "end_seconds",
                     "start_hms", "end_hms", "duration_seconds"])
    rows = [(s, "keep") for s in analysis.keep_segments] + [
        (s, "cut_silence") for s in analysis.silence_segments
    ]
    for i, (seg, action) in enumerate(sorted(rows, key=lambda r: r[0].start), 1):
        writer.writerow([
            i, action, f"{seg.start:.3f}", f"{seg.end:.3f}",
            format_hms(seg.start), format_hms(seg.end), f"{seg.duration:.3f}",
        ])
    return buffer.getvalue()


def _edl_timecode(seconds: float, fps: int = 25) -> str:
    total_frames = int(round(seconds * fps))
    frames = total_frames % fps
    total_seconds = total_frames // fps
    s = total_seconds % 60
    m = (total_seconds // 60) % 60
    h = total_seconds // 3600
    return f"{h:02d}:{m:02d}:{s:02d}:{frames:02d}"


def to_edl(analysis: Analysis, fps: int = 25) -> str:
    """Simple CMX3600-style EDL of the keep segments.

    This is a starting point for an editor, not a guaranteed import for
    every NLE. The CSV cut list carries the same information losslessly.
    """
    lines = ["TITLE: EditPrep keep segments", "FCM: NON-DROP FRAME", ""]
    record_cursor = 0.0
    for i, seg in enumerate(analysis.keep_segments, 1):
        record_end = record_cursor + seg.duration
        lines.append(
            f"{i:03d}  AX       V     C        "
            f"{_edl_timecode(seg.start, fps)} {_edl_timecode(seg.end, fps)} "
            f"{_edl_timecode(record_cursor, fps)} {_edl_timecode(record_end, fps)}"
        )
        lines.append(f"* FROM CLIP NAME: {analysis.source}")
        record_cursor = record_end
    return "\n".join(lines) + "\n"


def to_chapters(analysis: Analysis, every_seconds: float = 300.0) -> str:
    """YouTube chapter template with placeholder titles to rename."""
    lines = [
        "# YouTube chapters template",
        "# Rename each title. YouTube needs the first chapter at 0:00,",
        "# at least 3 chapters, and each chapter at least 10 seconds.",
        "",
        "0:00 Intro",
    ]
    t = every_seconds
    index = 2
    while t < analysis.duration - 10:
        lines.append(f"{format_timestamp(t)} Chapter {index} - rename me")
        t += every_seconds
        index += 1
    if index <= 3 and analysis.duration > 30:
        # Guarantee a minimal valid-looking template for short videos.
        third = max(20.0, analysis.duration / 2)
        lines.append(f"{format_timestamp(third)} Chapter {index} - rename me")
    return "\n".join(lines) + "\n"

"""Core analysis helpers for EditPrep.

Everything here shells out to ffprobe/ffmpeg, which must be on PATH.
No network access, no uploads: media never leaves the local machine.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


class EditPrepError(RuntimeError):
    """Raised when analysis cannot continue."""


@dataclass
class Segment:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict:
        return {
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "duration": round(self.duration, 3),
        }


@dataclass
class Analysis:
    source: str
    duration: float
    format_name: str | None
    streams: list[dict]
    silence_segments: list[Segment]
    keep_segments: list[Segment]
    loudness: dict = field(default_factory=dict)
    silence_threshold_db: float = -35.0
    min_silence: float = 0.6

    @property
    def silence_total(self) -> float:
        return sum(s.duration for s in self.silence_segments)

    @property
    def keep_total(self) -> float:
        return sum(s.duration for s in self.keep_segments)

    def to_dict(self) -> dict:
        return {
            "tool": "editprep",
            "version": "0.1.0",
            "source": self.source,
            "duration_seconds": round(self.duration, 3),
            "duration_hms": format_hms(self.duration),
            "format": self.format_name,
            "streams": self.streams,
            "loudness": self.loudness,
            "settings": {
                "silence_threshold_db": self.silence_threshold_db,
                "min_silence_seconds": self.min_silence,
            },
            "silence_segments": [s.to_dict() for s in self.silence_segments],
            "keep_segments": [s.to_dict() for s in self.keep_segments],
            "totals": {
                "silence_seconds": round(self.silence_total, 3),
                "keep_seconds": round(self.keep_total, 3),
                "silence_percent": round(
                    100.0 * self.silence_total / self.duration, 2
                )
                if self.duration
                else 0.0,
            },
        }


def format_hms(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_timestamp(seconds: float) -> str:
    """YouTube chapter style timestamp (M:SS or H:MM:SS)."""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def require_tools() -> None:
    missing = [t for t in ("ffmpeg", "ffprobe") if shutil.which(t) is None]
    if missing:
        raise EditPrepError(
            "Missing required tool(s): "
            + ", ".join(missing)
            + ". Install ffmpeg (https://ffmpeg.org/download.html) and retry."
        )


def probe(path: Path) -> dict:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise EditPrepError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    return json.loads(result.stdout)


_SILENCE_START = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)")


def parse_silence_log(text: str, duration: float) -> list[Segment]:
    """Parse ffmpeg silencedetect stderr into segments."""
    segments: list[Segment] = []
    pending_start: float | None = None
    for line in text.splitlines():
        start_match = _SILENCE_START.search(line)
        if start_match:
            pending_start = float(start_match.group(1))
            continue
        end_match = _SILENCE_END.search(line)
        if end_match:
            end = float(end_match.group(1))
            start = pending_start if pending_start is not None else max(
                0.0, end - float(end_match.group(2))
            )
            segments.append(Segment(start=start, end=min(end, duration)))
            pending_start = None
    if pending_start is not None and pending_start < duration:
        segments.append(Segment(start=pending_start, end=duration))
    return segments


def detect_silence(
    path: Path, threshold_db: float, min_silence: float, duration: float
) -> list[Segment]:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(path),
        "-af",
        f"silencedetect=noise={threshold_db}dB:d={min_silence}",
        "-f",
        "null",
        "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise EditPrepError(f"ffmpeg silence detection failed: {result.stderr[-500:]}")
    return parse_silence_log(result.stderr, duration)


def measure_loudness(path: Path) -> dict:
    """Integrated loudness via ffmpeg loudnorm analysis pass (best effort)."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(path),
        "-vn",
        "-af",
        "loudnorm=print_format=json",
        "-f",
        "null",
        "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    match = re.search(r"\{\s*\"input_i\".*?\}", result.stderr, re.DOTALL)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return {
        "integrated_lufs": _to_float(data.get("input_i")),
        "true_peak_dbtp": _to_float(data.get("input_tp")),
        "loudness_range_lu": _to_float(data.get("input_lra")),
        "threshold_lufs": _to_float(data.get("input_thresh")),
        "note": "Measured with ffmpeg loudnorm. YouTube normalizes to about -14 LUFS.",
    }


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def keep_segments_from_silence(
    silence: list[Segment], duration: float, padding: float = 0.15
) -> list[Segment]:
    """Invert silence into keep segments, keeping a little padding."""
    keeps: list[Segment] = []
    cursor = 0.0
    for seg in sorted(silence, key=lambda s: s.start):
        keep_end = min(duration, seg.start + padding)
        if keep_end > cursor:
            keeps.append(Segment(start=cursor, end=keep_end))
        cursor = max(cursor, seg.end - padding)
    if cursor < duration:
        keeps.append(Segment(start=max(0.0, cursor), end=duration))
    # Merge overlaps created by padding.
    merged: list[Segment] = []
    for seg in keeps:
        if merged and seg.start <= merged[-1].end:
            merged[-1] = Segment(merged[-1].start, max(merged[-1].end, seg.end))
        else:
            merged.append(seg)
    return [s for s in merged if s.duration > 0.01]


def analyze(
    path: Path,
    threshold_db: float = -35.0,
    min_silence: float = 0.6,
    padding: float = 0.15,
    loudness: bool = True,
) -> Analysis:
    require_tools()
    if not path.is_file():
        raise EditPrepError(f"File not found: {path}")
    info = probe(path)
    fmt = info.get("format", {})
    duration = _to_float(fmt.get("duration")) or 0.0
    streams = []
    for stream in info.get("streams", []):
        streams.append(
            {
                "index": stream.get("index"),
                "type": stream.get("codec_type"),
                "codec": stream.get("codec_name"),
                "width": stream.get("width"),
                "height": stream.get("height"),
                "sample_rate": stream.get("sample_rate"),
                "channels": stream.get("channels"),
            }
        )
    if not any(s["type"] == "audio" for s in streams):
        raise EditPrepError("No audio stream found; silence detection needs audio.")
    silence = detect_silence(path, threshold_db, min_silence, duration)
    keeps = keep_segments_from_silence(silence, duration, padding)
    return Analysis(
        source=str(path),
        duration=duration,
        format_name=fmt.get("format_name"),
        streams=streams,
        silence_segments=silence,
        keep_segments=keeps,
        loudness=measure_loudness(path) if loudness else {},
        silence_threshold_db=threshold_db,
        min_silence=min_silence,
    )

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from editprep.core import (
    Segment,
    analyze,
    format_hms,
    format_timestamp,
    keep_segments_from_silence,
    parse_silence_log,
)
from editprep.reports import to_chapters, to_csv_cutlist, to_edl, to_markdown
from editprep.core import Analysis


def test_format_hms():
    assert format_hms(0) == "00:00"
    assert format_hms(65) == "01:05"
    assert format_hms(3661) == "01:01:01"


def test_format_timestamp():
    assert format_timestamp(0) == "0:00"
    assert format_timestamp(125) == "2:05"
    assert format_timestamp(3725) == "1:02:05"


def test_parse_silence_log():
    log = """
[silencedetect @ 0x0] silence_start: 2.0
[silencedetect @ 0x0] silence_end: 4.5 | silence_duration: 2.5
[silencedetect @ 0x0] silence_start: 8.0
"""
    segments = parse_silence_log(log, duration=10.0)
    assert [(s.start, s.end) for s in segments] == [(2.0, 4.5), (8.0, 10.0)]


def test_keep_segments_inverts_silence_with_padding():
    silence = [Segment(2.0, 4.0), Segment(6.0, 7.0)]
    keeps = keep_segments_from_silence(silence, duration=10.0, padding=0.0)
    assert [(s.start, s.end) for s in keeps] == [(0.0, 2.0), (4.0, 6.0), (7.0, 10.0)]


def _sample_analysis() -> Analysis:
    return Analysis(
        source="talk.mp4",
        duration=600.0,
        format_name="mov,mp4",
        streams=[{"index": 0, "type": "video", "codec": "h264",
                  "width": 1920, "height": 1080,
                  "sample_rate": None, "channels": None}],
        silence_segments=[Segment(10.0, 12.0)],
        keep_segments=[Segment(0.0, 10.0), Segment(12.0, 600.0)],
        loudness={"integrated_lufs": -16.0, "true_peak_dbtp": -1.5,
                  "loudness_range_lu": 7.0},
    )


def test_reports_contain_expected_content():
    analysis = _sample_analysis()
    assert "Silence found" in to_markdown(analysis)
    csv_text = to_csv_cutlist(analysis)
    assert "cut_silence" in csv_text and "keep" in csv_text
    assert "TITLE: EditPrep" in to_edl(analysis)
    chapters = to_chapters(analysis, every_seconds=300)
    assert "0:00 Intro" in chapters and "5:00" in chapters


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_analyze_generated_media(tmp_path):
    media = tmp_path / "sample.wav"
    # 2s tone, 2s silence, 2s tone.
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=2",
            "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
            "-map", "[out]", str(media),
        ],
        check=True,
    )
    analysis = analyze(media)
    assert analysis.duration == pytest.approx(6.0, abs=0.2)
    assert len(analysis.silence_segments) >= 1
    assert analysis.silence_total == pytest.approx(2.0, abs=0.4)
    assert analysis.loudness.get("integrated_lufs") is not None

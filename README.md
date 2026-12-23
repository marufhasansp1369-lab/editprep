# EditPrep

Prepare raw footage for editing, before you open your editor.

EditPrep is a small local command-line tool for video editors. Give it a
video or audio file and it tells you where the silence is, how loud the
audio is, and exports a cut list you can work from. Everything runs on
your own computer with [ffmpeg](https://ffmpeg.org/). Nothing is uploaded.

Built by Maruf Hasan, a video editor who got tired of scrubbing through
raw footage just to find the pauses.

## What it does today

- **Silence detection** — finds pauses below a threshold you choose
  (default: quieter than -35 dB for at least 0.6 seconds).
- **Keep segments** — the parts worth keeping, with a little padding
  around speech so words are not clipped.
- **Loudness check** — integrated loudness (LUFS), true peak and
  loudness range, measured with ffmpeg's loudnorm analysis. Useful
  because YouTube normalizes playback to about -14 LUFS.
- **File summary** — duration, format, video resolution, audio sample
  rate and channels.
- **Exports** for every analysis:
  - `*.report.md` — human-readable Markdown report
  - `*.editprep.json` — machine-readable data
  - `*.cutlist.csv` — keep/cut segments for spreadsheets or scripts
  - `*.edl` — simple CMX3600-style EDL of the keep segments
    (a starting point; check the import in your editor)
  - `*.chapters.txt` — YouTube chapter template with placeholder
    titles for you to rename

See [`examples/sample-output/`](examples/sample-output/) for real output
from a generated 6-second test clip (tone, 2 seconds of silence, tone).

## What it does not do (yet)

Honest roadmap — none of this exists in the current version:

- Transcription or subtitles
- AI chapter titles from speech
- Thumbnail readability checks
- Automatic cutting/rendering of the trimmed video
- Direct DaVinci Resolve / Premiere Pro project export

If you want one of these, open an issue or send a pull request.

## Requirements

- Python 3.10 or newer
- `ffmpeg` and `ffprobe` on your PATH
  ([download](https://ffmpeg.org/download.html), or
  `brew install ffmpeg` on macOS, `sudo apt install ffmpeg` on Debian/Ubuntu)

## Installation

From a clone of this repository:

```bash
git clone <repository-url>
cd editprep
pip install .
```

Or run it without installing:

```bash
PYTHONPATH=src python3 -m editprep.cli analyze raw-footage.mp4
```

## Usage

```bash
editprep analyze raw-footage.mp4
```

Output goes to `editprep-output/` by default. Options:

```bash
# Choose the output folder
editprep analyze interview.mov -o interview-prep

# Quieter room, shorter pauses: stricter threshold
editprep analyze podcast.wav --threshold -40 --min-silence 0.4

# Keep more breathing room around speech
editprep analyze talk.mp4 --padding 0.3

# Chapter template every 2 minutes instead of 5
editprep analyze lecture.mp4 --chapter-every 120

# Skip the loudness pass (faster on long files)
editprep analyze long-video.mp4 --no-loudness
```

Example output:

```text
Duration: 00:06
Silence: 2.0s in 1 segment(s); keep 4.3s
Loudness: -22.12 LUFS, true peak -17.81 dBTP
Wrote 5 files to editprep-output/
```

**Always listen before cutting.** Quiet speech, whispers and soft
endings of words can look like silence to any threshold-based tool.
EditPrep gives you candidates, not final edit decisions.

## Development

```bash
pip install pytest
python3 -m pytest
```

## License

MIT — see [LICENSE](LICENSE).

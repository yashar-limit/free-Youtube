# YouTube-free

Open-source desktop audio/video downloader for Linux, powered by yt-dlp.

## Features
- Download video & audio from YouTube and 1500+ other websites (yt-dlp engine)
- Video: best available stream up to 4K/8K; Audio: MP3, M4A, Opus, FLAC, WAV
- Playlist & channel detection, every item is queued individually
- Download queue with pause, resume, retry and cancel
- Optional metadata, thumbnail and subtitle embedding
- Search YouTube and download a result directly in the app
- Light / dark / system theme
- Live speed, ETA and progress for every download
- Desktop notification when a download finishes
- Command line: `youtube-free <url>` (opens the app with the URL queued) and
  `youtube-free --download [--audio] <url>` (headless download)

## Install on Zorin OS / Ubuntu / Debian

### Option 1: from source (recommended)
```bash
git clone https://github.com/yashar-limit/free-Youtube.git
cd free-Youtube
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
sudo apt install ffmpeg
youtube-free
```

### Option 2: run without installing
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # or: pip install PyQt6 yt-dlp
PYTHONPATH=src python -m youtube_free
```

## Usage

```bash
# open the app and queue a link
youtube-free "https://www.youtube.com/watch?v=..."

# download in the terminal
youtube-free --download "https://www.youtube.com/watch?v=..."
youtube-free --download --audio "https://www.youtube.com/watch?v=..."

# run the test suite
pip install -e ".[dev]"
pytest
```

Downloads are saved to `~/Downloads/red-enhanced` by default; change it in **Settings**.

## Requirements
- Python 3.10+
- PyQt6
- yt-dlp
- ffmpeg (audio conversion, merging and embedding)

## Troubleshooting
- **"ffmpeg not found"** — install it with `sudo apt install ffmpeg`.
- **A download shows `error`** — hover the row to read the full yt-dlp message, then press retry.
- **Age restricted or private videos** — export cookies to a Netscape `cookies.txt` and place it at
  `~/.config/red-enhanced/cookies.txt`; the app picks it up automatically.
- **Slow downloads** — lower *Max concurrent downloads* in Settings if your connection is shared.

## License
GPL-3.0-or-later. See LICENSE.

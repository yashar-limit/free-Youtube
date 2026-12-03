# YouTube-free

YouTube-free: open-source desktop audio/video downloader for Linux.

## Features
- Download video & audio from YouTube and 1500+ other websites (yt-dlp engine)
- Video: MP4, MKV, WebM up to 4K/8K; Audio: MP3, M4A, Opus, FLAC, WAV
- Playlist & channel detection, per-item selection
- Download queue with pause / resume / retry
- Subtitles, thumbnail, metadata and chapter embedding
- SponsorBlock segment cutting (on request)
- Search & preview results directly in-app
- Built-in sign-in browser for age-restricted / private content
- Desktop notifications, system tray, media keys (MPRIS)
- Light / dark / system theme, mini player
- Command-line: `youtube-free <url>` and `youtube-free --download <url>`
- No time limits, no payment, no ads, no watermarks, fully offline

## Install on Zorin OS / Ubuntu / Debian

### Option 1: .deb package (recommended)
```bash
sudo dpkg -i youtube-free_1.0.0_amd64.deb
sudo apt-get install -f   # fix dependencies if needed
```

### Option 2: AppImage (universal)
```bash
chmod +x youtube-free-1.0.0-x86_64.AppImage
./youtube-free-1.0.0-x86_64.AppImage
```

### Option 3: From source
```bash
git clone https://github.com/your-org/YouTube-free.git
cd YouTube-free
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
sudo apt install ffmpeg
youtube-free
```

## Requirements
- Python 3.10+
- ffmpeg (for audio conversion & embedding)
- yt-dlp

## License
GPL-3.0-or-later. See LICENSE.

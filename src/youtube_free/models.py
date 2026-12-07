"""Data models for downloads, queue and history."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

QUEUED = "queued"
DOWNLOADING = "downloading"
PAUSED = "paused"
COMPLETED = "completed"
ERROR = "error"
CANCELLED = "cancelled"

FINISHED_STATES = (COMPLETED, CANCELLED, ERROR)


def human_duration(seconds: Optional[float]) -> str:
    """Format seconds as ``1:02:03`` / ``2:03``."""
    if not seconds or seconds < 0:
        return ""
    seconds = int(seconds)
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def human_size(num_bytes: Optional[float]) -> str:
    """Format a byte count as ``12.3 MB``."""
    if not num_bytes or num_bytes < 0:
        return ""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


@dataclass
class MediaInfo:
    """Metadata about a media item fetched from a URL."""

    url: str
    title: str = ""
    uploader: str = ""
    duration: int = 0  # seconds
    view_count: Optional[int] = None
    upload_date: str = ""
    thumbnail: str = ""
    webpage_url: str = ""
    ext: str = ""
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[int] = None
    filesize: Optional[int] = None
    is_playlist: bool = False
    playlist_title: str = ""
    entries: list["MediaInfo"] = field(default_factory=list)

    @property
    def duration_str(self) -> str:
        return human_duration(self.duration)


@dataclass
class DownloadItem:
    """A single entry in the download queue."""

    id: str
    url: str
    title: str = ""
    status: str = QUEUED
    progress: float = 0.0
    total_bytes: Optional[int] = None
    downloaded_bytes: int = 0
    speed: float = 0.0
    eta: Optional[int] = None
    error: str = ""
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    filepath: str = ""
    format_id: str = ""
    audio_only: bool = False
    retries: int = 0
    max_retries: int = 3

    @property
    def progress_percent(self) -> float:
        return min(self.progress, 1.0) * 100.0

    @property
    def elapsed(self) -> float:
        if not self.started_at:
            return 0.0
        end = self.finished_at or time.time()
        return max(0.0, end - self.started_at)

    @property
    def is_finished(self) -> bool:
        return self.status in FINISHED_STATES

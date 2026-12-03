"""Data models for downloads, queue and history."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional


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
        if not self.duration:
            return ""
        h, rem = divmod(self.duration, 3600)
        m, s = divmod(rem, 60)
        if h:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m}:{s:02d}"


@dataclass
class DownloadItem:
    """A single entry in the download queue."""

    id: str
    url: str
    title: str = ""
    status: str = "queued"  # queued, downloading, paused, completed, error, cancelled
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
        return self.progress * 100.0

    @property
    def elapsed(self) -> float:
        if not self.started_at:
            return 0.0
        end = self.finished_at or time.time()
        return end - self.started_at

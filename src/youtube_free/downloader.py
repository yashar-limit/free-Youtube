"""Download engine wrapping yt-dlp with progress reporting and queue management."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional

import yt_dlp
from yt_dlp.utils import DownloadError

from .config import (
    CONFIG_FILE,
    DATA_DIR,
    DEFAULT_FORMAT,
    DEFAULT_AUDIO_FORMAT,
    DEFAULT_AUDIO_QUALITY,
    QUEUE_FILE,
)
from .models import DownloadItem, MediaInfo


class DownloadEngine:
    """Wraps yt-dlp to fetch info and run downloads in background threads."""

    def __init__(self, on_progress: Optional[Callable[[DownloadItem], None]] = None,
                 on_status: Optional[Callable[[DownloadItem], None]] = None,
                 on_log: Optional[Callable[[str], None]] = None):
        self.on_progress = on_progress
        self.on_status = on_status
        self.on_log = on_log
        self._lock = threading.Lock()
        self._items: dict[str, DownloadItem] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._stop_flags: dict[str, bool] = {}
        self._pause_flags: dict[str, bool] = {}
        self.max_concurrent = 3
        self.download_path = str(Path.home() / "Downloads" / "Red Enhanced")
        self.cookies_file: Optional[str] = None
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        Path(self.download_path).mkdir(parents=True, exist_ok=True)

    def log(self, message: str) -> None:
        if self.on_log:
            self.on_log(message)

    def _progress_hook(self, d: dict) -> None:
        item_id = d.get("info_dict", {}).get("id") or d.get("item_id")
        if not item_id:
            return
        item = self._items.get(item_id)
        if not item:
            return
        status = d.get("status")
        if status == "downloading":
            item.status = "downloading"
            item.downloaded_bytes = d.get("downloaded_bytes", 0) or 0
            item.total_bytes = d.get("total_bytes") or d.get("total_bytes_estimate") or item.total_bytes
            item.progress = (item.downloaded_bytes / item.total_bytes) if item.total_bytes else 0.0
            item.speed = d.get("speed") or 0.0
            item.eta = d.get("eta")
            if self.on_progress:
                self.on_progress(item)
        elif status == "finished":
            item.status = "completed"
            item.progress = 1.0
            item.finished_at = __import__("time").time()
            if self.on_status:
                self.on_status(item)
        if self.on_progress and status in ("downloading", "finished"):
            self.on_progress(item)

    def _build_ydl_opts(self, item: DownloadItem, audio_only: bool) -> dict:
        outtmpl = str(Path(self.download_path) / "%(title)s.%(ext)s")
        if audio_only:
            format_sel = "bestaudio/best"
            postprocessors = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": item.format_id or DEFAULT_AUDIO_FORMAT,
                    "preferredquality": DEFAULT_AUDIO_QUALITY,
                },
                {"key": "FFmpegMetadata"},
                {"key": "EmbedThumbnail"},
            ]
        else:
            format_sel = item.format_id or DEFAULT_FORMAT
            postprocessors = [
                {"key": "FFmpegMetadata"},
                {"key": "EmbedThumbnail"},
            ]

        opts = {
            "format": format_sel,
            "outtmpl": outtmpl,
            "noplaylist": False,
            "ignoreerrors": True,
            "retries": item.max_retries,
            "fragment_retries": item.max_retries,
            "concurrent_fragment_downloads": 5,
            "progress_hooks": [self._progress_hook],
            "quiet": True,
            "no_warnings": True,
            "postprocessors": postprocessors,
            "writesubtitles": True,
            "embedsubtitles": True,
            "writethumbnail": True,
            "writeinfojson": False,
        }
        if self.cookies_file and Path(self.cookies_file).exists():
            opts["cookiefile"] = self.cookies_file
        return opts

    def fetch_info(self, url: str) -> MediaInfo:
        """Fetch metadata for a URL without downloading."""
        opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
        }
        if self.cookies_file and Path(self.cookies_file).exists():
            opts["cookiefile"] = self.cookies_file
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return self._info_to_media(info)

    @staticmethod
    def _info_to_media(info: dict) -> MediaInfo:
        entries = []
        if info.get("_type") == "playlist" or info.get("entries"):
            for e in (info.get("entries") or []):
                if e:
                    entries.append(MediaInfo(
                        url=e.get("webpage_url") or e.get("url", ""),
                        title=e.get("title", ""),
                        uploader=e.get("uploader", ""),
                        duration=e.get("duration") or 0,
                        thumbnail=e.get("thumbnail", ""),
                        webpage_url=e.get("webpage_url", ""),
                        ext=e.get("ext", ""),
                    ))
            return MediaInfo(
                url=info.get("webpage_url", info.get("url", "")),
                title=info.get("title", ""),
                uploader=info.get("uploader", ""),
                duration=info.get("duration") or 0,
                thumbnail=info.get("thumbnail", ""),
                webpage_url=info.get("webpage_url", ""),
                is_playlist=True,
                playlist_title=info.get("title", ""),
                entries=entries,
            )
        return MediaInfo(
            url=info.get("webpage_url", info.get("url", "")),
            title=info.get("title", ""),
            uploader=info.get("uploader", ""),
            duration=info.get("duration") or 0,
            view_count=info.get("view_count"),
            upload_date=info.get("upload_date", ""),
            thumbnail=info.get("thumbnail", ""),
            webpage_url=info.get("webpage_url", ""),
            ext=info.get("ext", ""),
            width=info.get("width"),
            height=info.get("height"),
            fps=info.get("fps"),
            filesize=info.get("filesize") or info.get("filesize_approx"),
        )

    def add(self, item: DownloadItem, audio_only: bool = False) -> None:
        with self._lock:
            self._items[item.id] = item
        self._save_queue()
        self._maybe_start(item.id, audio_only)

    def _maybe_start(self, item_id: str, audio_only: bool) -> None:
        with self._lock:
            running = sum(1 for t in self._threads.values() if t.is_alive())
            if running >= self.max_concurrent:
                return
            if item_id in self._threads and self._threads[item_id].is_alive():
                return
            self._stop_flags[item_id] = False
            self._pause_flags[item_id] = False
        thread = threading.Thread(target=self._run_download, args=(item_id, audio_only), daemon=True)
        with self._lock:
            self._threads[item_id] = thread
        thread.start()

    def _run_download(self, item_id: str, audio_only: bool) -> None:
        item = self._items[item_id]
        item.status = "downloading"
        item.started_at = __import__("time").time()
        if self.on_status:
            self.on_status(item)
        try:
            opts = self._build_ydl_opts(item, audio_only)
            # tag item so progress hook can find it
            opts["item_id"] = item_id
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([item.url])
            if item.status != "completed":
                item.status = "completed"
                item.progress = 1.0
                item.finished_at = __import__("time").time()
        except DownloadError as exc:
            item.status = "error"
            item.error = str(exc)
            self.log(f"Download error for {item_id}: {exc}")
        except Exception as exc:  # noqa: BLE001
            item.status = "error"
            item.error = str(exc)
            self.log(f"Unexpected error for {item_id}: {exc}")
        finally:
            if self.on_status:
                self.on_status(item)
            self._save_queue()
            with self._lock:
                self._threads.pop(item_id, None)
            self._process_queue(audio_only)

    def _process_queue(self, audio_only: bool) -> None:
        with self._lock:
            running = sum(1 for t in self._threads.values() if t.is_alive())
            if running >= self.max_concurrent:
                return
            pending = [iid for iid, it in self._items.items()
                       if it.status == "queued" and iid not in self._threads]
        for item_id in pending:
            self._maybe_start(item_id, audio_only)

    def pause(self, item_id: str) -> None:
        with self._lock:
            self._pause_flags[item_id] = True
        item = self._items.get(item_id)
        if item:
            item.status = "paused"
            if self.on_status:
                self.on_status(item)

    def resume(self, item_id: str, audio_only: bool = False) -> None:
        item = self._items.get(item_id)
        if not item:
            return
        with self._lock:
            self._pause_flags[item_id] = False
        item.status = "downloading"
        if self.on_status:
            self.on_status(item)
        self._maybe_start(item_id, audio_only)

    def cancel(self, item_id: str) -> None:
        with self._lock:
            self._stop_flags[item_id] = True
        item = self._items.get(item_id)
        if item:
            item.status = "cancelled"
            if self.on_status:
                self.on_status(item)

    def retry(self, item_id: str, audio_only: bool = False) -> None:
        item = self._items.get(item_id)
        if not item:
            return
        item.retries += 1
        item.status = "queued"
        item.progress = 0.0
        item.error = ""
        if self.on_status:
            self.on_status(item)
        self._maybe_start(item_id, audio_only)

    def get_item(self, item_id: str) -> Optional[DownloadItem]:
        with self._lock:
            return self._items.get(item_id)

    def all_items(self) -> list[DownloadItem]:
        with self._lock:
            return list(self._items.values())

    def save_queue(self) -> None:
        self._save_queue()

    def _save_queue(self) -> None:
        try:
            data = [
                {
                    "id": it.id,
                    "url": it.url,
                    "title": it.title,
                    "status": it.status,
                    "progress": it.progress,
                    "total_bytes": it.total_bytes,
                    "downloaded_bytes": it.downloaded_bytes,
                    "speed": it.speed,
                    "eta": it.eta,
                    "error": it.error,
                    "created_at": it.created_at,
                    "started_at": it.started_at,
                    "finished_at": it.finished_at,
                    "filepath": it.filepath,
                    "format_id": it.format_id,
                    "audio_only": it.audio_only,
                    "retries": it.retries,
                    "max_retries": it.max_retries,
                }
                for it in self.all_items()
            ]
            QUEUE_FILE.write_text(json.dumps(data, indent=2))
        except Exception:  # noqa: BLE001
            pass

    def load_queue(self) -> list[DownloadItem]:
        try:
            data = json.loads(QUEUE_FILE.read_text())
            items = []
            for d in data:
                item = DownloadItem(
                    id=d["id"],
                    url=d["url"],
                    title=d.get("title", ""),
                    status=d.get("status", "queued"),
                    progress=d.get("progress", 0.0),
                    total_bytes=d.get("total_bytes"),
                    downloaded_bytes=d.get("downloaded_bytes", 0),
                    speed=d.get("speed", 0.0),
                    eta=d.get("eta"),
                    error=d.get("error", ""),
                    created_at=d.get("created_at", __import__("time").time()),
                    started_at=d.get("started_at"),
                    finished_at=d.get("finished_at"),
                    filepath=d.get("filepath", ""),
                    format_id=d.get("format_id", ""),
                    audio_only=d.get("audio_only", False),
                    retries=d.get("retries", 0),
                    max_retries=d.get("max_retries", 3),
                )
                items.append(item)
                with self._lock:
                    self._items[item.id] = item
            return items
        except Exception:  # noqa: BLE001
            return []

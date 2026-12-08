"""Download engine wrapping yt-dlp with progress reporting and queue management."""

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from . import config as cfg
from .models import (
    CANCELLED,
    COMPLETED,
    DOWNLOADING,
    ERROR,
    PAUSED,
    QUEUED,
    DownloadItem,
    MediaInfo,
)


_YTDLP = None


def _ytdlp():
    """Import yt-dlp on first use.

    Fetching it costs ~230 ms, which used to delay the first window frame; the
    GUI now only pays it when a download or a metadata lookup actually starts
    (always on a worker thread).
    """
    global _YTDLP
    if _YTDLP is None:
        import yt_dlp as module

        _YTDLP = module
    return _YTDLP


def _ytdlp_errors() -> tuple[type[Exception], type[Exception]]:
    from yt_dlp.utils import DownloadCancelled, DownloadError

    return DownloadCancelled, DownloadError


class DownloadEngine:
    """Runs yt-dlp downloads on background threads with a bounded worker pool."""

    def __init__(
        self,
        settings: Optional[dict] = None,
        *,
        on_progress: Optional[Callable[[DownloadItem], None]] = None,
        on_status: Optional[Callable[[DownloadItem], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ):
        self.settings = dict(cfg.DEFAULT_SETTINGS)
        if settings:
            self.settings.update(settings)
        self.on_progress = on_progress
        self.on_status = on_status
        self.on_log = on_log

        self._lock = threading.RLock()
        self._items: dict[str, DownloadItem] = {}
        self._pending: list[str] = []
        self._active: set[str] = set()
        self._threads: dict[str, threading.Thread] = {}
        self._stop_requested: set[str] = set()
        self._pause_requested: set[str] = set()

        # Queue persistence is coalesced: rewriting the whole queue file for every
        # added item blocked playlist imports for seconds.
        self._save_lock = threading.Lock()
        self._save_interval = 1.0
        self._last_save = 0.0
        self._save_pending = False
        self._save_timer: Optional[threading.Timer] = None

        self.download_path = str(self.settings.get("download_path") or cfg.DOWNLOADS_DIR)
        try:
            self.max_concurrent = max(1, int(self.settings.get("max_concurrent_downloads", 3)))
        except (TypeError, ValueError):
            self.max_concurrent = 3
        try:
            self.fragment_concurrency = max(1, int(self.settings.get("fragment_concurrency", 8)))
        except (TypeError, ValueError):
            self.fragment_concurrency = 8

        self.cookies_file: Optional[str] = str(cfg.COOKIES_FILE) if cfg.COOKIES_FILE.exists() else None
        # Metadata is expensive to fetch (yt-dlp + network round trips); cache it
        # per URL for the lifetime of the engine so reopening the same link is
        # instant.
        self._info_cache: dict[str, MediaInfo] = {}
        cfg.ensure_dirs(self.download_path)

    # ------------------------------------------------------------------ helpers

    def log(self, message: str) -> None:
        if self.on_log:
            try:
                self.on_log(message)
            except Exception:  # noqa: BLE001 - logging must never break downloads
                pass

    def _emit_status(self, item: DownloadItem) -> None:
        if self.on_status:
            try:
                self.on_status(item)
            except Exception:  # noqa: BLE001
                pass

    def _emit_progress(self, item: DownloadItem) -> None:
        if self.on_progress:
            try:
                self.on_progress(item)
            except Exception:  # noqa: BLE001
                pass

    def apply_settings(self, settings: dict) -> None:
        """Apply changed settings (path, concurrency) without losing the queue."""
        self.settings.update(settings)
        self.download_path = str(self.settings.get("download_path") or cfg.DOWNLOADS_DIR)
        try:
            self.max_concurrent = max(1, int(self.settings.get("max_concurrent_downloads", 3)))
        except (TypeError, ValueError):
            self.max_concurrent = 3
        try:
            self.fragment_concurrency = max(1, int(self.settings.get("fragment_concurrency", 8)))
        except (TypeError, ValueError):
            self.fragment_concurrency = 8
        cfg.ensure_dirs(self.download_path)
        self.schedule()

    # ------------------------------------------------------------------ yt-dlp hooks

    def _progress_hook(self, item_id: str, data: dict) -> None:
        if item_id in self._stop_requested:
            # Raising from a progress hook is how yt-dlp aborts the transfer.
            raise _ytdlp_errors()[0](item_id)
        status = data.get("status")
        if status not in ("downloading", "finished"):
            return
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return
            if status == "downloading":
                item.status = DOWNLOADING
                item.downloaded_bytes = int(data.get("downloaded_bytes") or 0)
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                if total:
                    item.total_bytes = int(total)
                item.progress = (
                    min(item.downloaded_bytes / item.total_bytes, 1.0) if item.total_bytes else 0.0
                )
                item.speed = float(data.get("speed") or 0.0)
                item.eta = data.get("eta")
            else:  # finished
                item.progress = 1.0
                item.speed = 0.0
                item.eta = 0
            filename = data.get("filename")
            if filename:
                item.filepath = str(filename)
        self._emit_progress(item)

    def _postprocessor_hook(self, item_id: str, data: dict) -> None:
        if item_id in self._stop_requested:
            raise _ytdlp_errors()[0](item_id)
        info = data.get("info_dict") or {}
        filepath = info.get("filepath") or info.get("_filename")
        if not filepath:
            return
        with self._lock:
            item = self._items.get(item_id)
            if item is not None:
                item.filepath = str(filepath)

    # ------------------------------------------------------------------ options

    def _build_ydl_opts(self, item: DownloadItem) -> dict:
        settings = self.settings
        audio_only = item.audio_only
        embed_metadata = bool(settings.get("embed_metadata", True))
        embed_thumbnail = bool(settings.get("embed_thumbnail", True))
        embed_subtitles = bool(settings.get("embed_subtitles", False)) and not audio_only

        postprocessors: list[dict] = []
        if audio_only:
            codec = item.format_id or settings.get("default_audio_format") or cfg.DEFAULT_AUDIO_FORMAT
            postprocessors.append(
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": codec,
                    "preferredquality": str(settings.get("default_audio_quality", cfg.DEFAULT_AUDIO_QUALITY)),
                }
            )
        if embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
        if embed_thumbnail:
            postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        if embed_subtitles:
            postprocessors.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})

        if audio_only:
            format_selector = "bestaudio/best"
        else:
            format_selector = item.format_id or settings.get("default_format") or cfg.DEFAULT_FORMAT

        opts: dict = {
            "format": format_selector,
            "outtmpl": {"default": str(Path(self.download_path) / "%(title).150B [%(id)s].%(ext)s")},
            "noplaylist": True,
            "ignoreerrors": False,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "retries": max(1, item.max_retries),
            "fragment_retries": max(1, item.max_retries),
            "socket_timeout": 30,
            "concurrent_fragment_downloads": self.fragment_concurrency,
            "http_chunk_size": 10 * 1024 * 1024,
            "writethumbnail": embed_thumbnail,
            "progress_hooks": [lambda data: self._progress_hook(item.id, data)],
            "postprocessor_hooks": [lambda data: self._postprocessor_hook(item.id, data)],
        }
        if postprocessors:
            opts["postprocessors"] = postprocessors
        if embed_subtitles:
            langs = settings.get("subtitle_langs") or ["en"]
            opts["writesubtitles"] = True
            opts["subtitleslangs"] = list(langs)
            opts["subtitlesformat"] = "srt/best"
        # aria2c is dramatically faster than yt-dlp's built-in downloader when
        # it is available (multi-connection, segmented downloads).
        if shutil.which("aria2c"):
            opts["external_downloader"] = "aria2c"
            opts["external_downloader_args"] = ["-x", "16", "-s", "16", "-k", "1M"]
        if self.cookies_file and Path(self.cookies_file).exists():
            opts["cookiefile"] = self.cookies_file
        return opts

    # ------------------------------------------------------------------ metadata

    def fetch_info(self, url: str) -> MediaInfo:
        """Fetch metadata for a URL without downloading."""
        with self._lock:
            cached = self._info_cache.get(url)
        if cached is not None:
            return cached
        opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "socket_timeout": 20,
            "skip_download": True,
            "writethumbnail": False,
            "writesubtitles": False,
        }
        if self.cookies_file and Path(self.cookies_file).exists():
            opts["cookiefile"] = self.cookies_file
        with _ytdlp().YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            raise _ytdlp_errors()[1](f"No media found at {url}")
        media = self._info_to_media(info)
        with self._lock:
            self._info_cache[url] = media
        return media

    def search(self, query: str, limit: int = 10) -> list[MediaInfo]:
        """Search YouTube and return flat results (no network work outside this call)."""
        opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "socket_timeout": 20,
            "playlist_items": f"1-{max(1, limit)}",
        }
        with _ytdlp().YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{max(1, limit)}:{query}", download=False)
        results: list[MediaInfo] = []
        for entry in (info or {}).get("entries") or []:
            if not entry:
                continue
            video_id = entry.get("id") or ""
            webpage = entry.get("webpage_url") or entry.get("url") or ""
            if webpage and not webpage.startswith("http"):
                webpage = f"https://www.youtube.com/watch?v={webpage}"
            if not webpage and video_id:
                webpage = f"https://www.youtube.com/watch?v={video_id}"
            results.append(
                MediaInfo(
                    url=webpage,
                    webpage_url=webpage,
                    title=entry.get("title") or "Untitled",
                    uploader=entry.get("uploader") or entry.get("channel") or "",
                    duration=int(entry.get("duration") or 0),
                    thumbnail=entry.get("thumbnail") or "",
                )
            )
        return results

    @staticmethod
    def _info_to_media(info: dict) -> MediaInfo:
        entries = []
        if info.get("_type") == "playlist" or info.get("entries"):
            for entry in info.get("entries") or []:
                if not entry:
                    continue
                entries.append(
                    MediaInfo(
                        url=entry.get("webpage_url") or entry.get("url", ""),
                        title=entry.get("title", ""),
                        uploader=entry.get("uploader", ""),
                        duration=int(entry.get("duration") or 0),
                        thumbnail=entry.get("thumbnail", ""),
                        webpage_url=entry.get("webpage_url", ""),
                        ext=entry.get("ext", ""),
                    )
                )
            return MediaInfo(
                url=info.get("webpage_url", info.get("url", "")),
                title=info.get("title", ""),
                uploader=info.get("uploader", ""),
                duration=int(info.get("duration") or 0),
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
            duration=int(info.get("duration") or 0),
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

    # ------------------------------------------------------------------ queue API

    def add(self, item: DownloadItem, audio_only: bool = False) -> None:
        item.audio_only = audio_only
        item.status = QUEUED
        with self._lock:
            self._items[item.id] = item
            if item.id not in self._pending:
                self._pending.append(item.id)
        self._save_queue()
        self.schedule()

    def schedule(self) -> None:
        """Start queued items until the concurrency limit is reached."""
        to_start: list[str] = []
        with self._lock:
            limit = max(1, self.max_concurrent)
            while len(self._active) + len(to_start) < limit:
                next_id = None
                for candidate in list(self._pending):
                    item = self._items.get(candidate)
                    if item is None or item.status != QUEUED:
                        self._pending.remove(candidate)
                        continue
                    if candidate in self._active:
                        continue
                    next_id = candidate
                    break
                if next_id is None:
                    break
                self._pending.remove(next_id)
                to_start.append(next_id)
            for item_id in to_start:
                self._active.add(item_id)
                thread = threading.Thread(
                    target=self._worker, args=(item_id,), name=f"dl-{item_id[:8]}", daemon=True
                )
                self._threads[item_id] = thread
        for item_id in to_start:
            thread = self._threads.get(item_id)
            if thread is not None:
                thread.start()

    def _worker(self, item_id: str) -> None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                self._active.discard(item_id)
                return
            item.status = DOWNLOADING
            item.started_at = item.started_at or time.time()
            item.finished_at = None
            item.error = ""
        self._emit_status(item)

        error_message = ""
        cancelled, download_error = _ytdlp_errors()
        try:
            with _ytdlp().YoutubeDL(self._build_ydl_opts(item)) as ydl:
                ydl.download([item.url])
        except cancelled:
            pass
        except download_error as exc:
            error_message = str(exc)
        except Exception as exc:  # noqa: BLE001 - report every failure to the UI
            error_message = str(exc) or exc.__class__.__name__
        finally:
            self._finish(item_id, error_message)

    def _finish(self, item_id: str, error_message: str) -> None:
        with self._lock:
            item = self._items.get(item_id)
            self._active.discard(item_id)
            self._threads.pop(item_id, None)
            stop_requested = item_id in self._stop_requested
            pause_requested = item_id in self._pause_requested
            self._stop_requested.discard(item_id)
            self._pause_requested.discard(item_id)
            if item is not None:
                item.speed = 0.0
                if stop_requested:
                    item.status = PAUSED if pause_requested else CANCELLED
                    if item.status == CANCELLED:
                        item.finished_at = time.time()
                elif error_message:
                    item.status = ERROR
                    item.error = error_message
                    item.finished_at = time.time()
                else:
                    item.status = COMPLETED
                    item.progress = 1.0
                    item.eta = 0
                    item.finished_at = time.time()
                    if not item.filepath:
                        match = item.title or ""
                        if match:
                            item.filepath = str(Path(self.download_path) / match)
        if error_message and item is not None:
            self.log(f"Download failed for {item.title or item.url}: {error_message}")
        self._emit_status(item)
        self._save_queue()
        self.schedule()

    def pause(self, item_id: str) -> None:
        started_worker = False
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return
            if item_id in self._active:
                self._pause_requested.add(item_id)
                self._stop_requested.add(item_id)
                started_worker = True
            elif item_id in self._pending:
                self._pending.remove(item_id)
            item.status = PAUSED
        self._save_queue()
        if started_worker:
            self._emit_status(item)

    def resume(self, item_id: str, audio_only: Optional[bool] = None) -> None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return
            self._stop_requested.discard(item_id)
            self._pause_requested.discard(item_id)
            if audio_only is not None:
                item.audio_only = audio_only
            if item_id in self._active:
                return
            item.status = QUEUED
            item.error = ""
            if item_id not in self._pending:
                self._pending.append(item_id)
        self._emit_status(item)
        self.schedule()

    def cancel(self, item_id: str) -> None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return
            self._stop_requested.add(item_id)
            self._pause_requested.discard(item_id)
            if item_id in self._pending:
                self._pending.remove(item_id)
            if item_id not in self._active:
                item.status = CANCELLED
                item.finished_at = time.time()
                item.speed = 0.0
        self._save_queue()
        self._emit_status(item)

    def retry(self, item_id: str) -> None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return
            if item_id in self._active:
                return
            item.retries += 1
            item.status = QUEUED
            item.progress = 0.0
            item.downloaded_bytes = 0
            item.error = ""
            item.speed = 0.0
            if item_id not in self._pending:
                self._pending.append(item_id)
        self._emit_status(item)
        self.schedule()

    def remove(self, item_id: str) -> None:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return
            if item_id in self._active:
                self._stop_requested.add(item_id)
                self._pause_requested.discard(item_id)
            if item_id in self._pending:
                self._pending.remove(item_id)
            del self._items[item_id]
        self._save_queue()

    def toggle(self, item_id: str) -> None:
        """Pause a running/queued item or resume a paused one."""
        item = self.get_item(item_id)
        if item is None:
            return
        if item.status in (DOWNLOADING, QUEUED):
            self.pause(item_id)
        elif item.status in (PAUSED, ERROR, CANCELLED):
            self.retry(item_id) if item.status == ERROR else self.resume(item_id)

    def clear_finished(self) -> list[str]:
        with self._lock:
            removable = [iid for iid, it in self._items.items() if it.is_finished]
        for item_id in removable:
            self.remove(item_id)
        return removable

    def get_item(self, item_id: str) -> Optional[DownloadItem]:
        with self._lock:
            return self._items.get(item_id)

    def all_items(self) -> list[DownloadItem]:
        with self._lock:
            return list(self._items.values())

    def has_active(self) -> bool:
        with self._lock:
            return bool(self._active)

    # ------------------------------------------------------------------ persistence

    def save_queue(self) -> None:
        """Write the queue to disk immediately (used when the app exits)."""
        self._save_queue(force=True)

    def _save_queue(self, *, force: bool = False) -> None:
        """Persist the queue, coalescing rapid calls into a single disk write."""
        now = time.monotonic()
        with self._save_lock:
            if not force and now - self._last_save < self._save_interval:
                self._save_pending = True
                if self._save_timer is None:
                    timer = threading.Timer(
                        self._save_interval - (now - self._last_save), self._flush_pending_save
                    )
                    timer.daemon = True
                    self._save_timer = timer
                    timer.start()
                return
            self._last_save = now
            self._save_pending = False
        with self._lock:
            payload = [
                {
                    "id": it.id,
                    "url": it.url,
                    "title": it.title,
                    "status": it.status,
                    "progress": it.progress,
                    "total_bytes": it.total_bytes,
                    "downloaded_bytes": it.downloaded_bytes,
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
                for it in self._items.values()
            ]
        try:
            cfg.atomic_write(cfg.QUEUE_FILE, json.dumps(payload, indent=2, ensure_ascii=False))
        except OSError:
            pass

    def _flush_pending_save(self) -> None:
        """Write a coalesced save from the debounce timer."""
        with self._save_lock:
            self._save_timer = None
            pending = self._save_pending
        if pending:
            self._save_queue(force=True)

    def load_queue(self) -> list[DownloadItem]:
        """Restore the saved queue; interrupted downloads become paused."""
        try:
            data = json.loads(cfg.QUEUE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []

        items: list[DownloadItem] = []
        now = time.time()
        with self._lock:
            for entry in data:
                if not isinstance(entry, dict) or not entry.get("id") or not entry.get("url"):
                    continue
                status = entry.get("status") or QUEUED
                if status in (DOWNLOADING, QUEUED):
                    status = QUEUED
                item = DownloadItem(
                    id=str(entry["id"]),
                    url=str(entry["url"]),
                    title=entry.get("title", ""),
                    status=status,
                    progress=float(entry.get("progress") or 0.0),
                    total_bytes=entry.get("total_bytes"),
                    downloaded_bytes=int(entry.get("downloaded_bytes") or 0),
                    eta=entry.get("eta"),
                    error=entry.get("error", ""),
                    created_at=float(entry.get("created_at") or now),
                    started_at=entry.get("started_at"),
                    finished_at=entry.get("finished_at"),
                    filepath=entry.get("filepath", ""),
                    format_id=entry.get("format_id", ""),
                    audio_only=bool(entry.get("audio_only")),
                    retries=int(entry.get("retries") or 0),
                    max_retries=int(entry.get("max_retries") or 3),
                )
                self._items[item.id] = item
                if item.status == QUEUED and item.id not in self._pending:
                    self._pending.append(item.id)
                items.append(item)
        return items

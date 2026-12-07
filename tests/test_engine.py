"""Offline tests for the download engine (no network access needed)."""

from __future__ import annotations

import json

import pytest
from yt_dlp.utils import DownloadCancelled

from youtube_free import config as cfg
from youtube_free.downloader import DownloadEngine
from youtube_free.models import DownloadItem


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    paths = {
        "CONFIG_DIR": tmp_path / "config",
        "DATA_DIR": tmp_path / "data",
        "CACHE_DIR": tmp_path / "cache",
        "DOWNLOADS_DIR": tmp_path / "downloads",
        "CONFIG_FILE": tmp_path / "config" / "settings.json",
        "QUEUE_FILE": tmp_path / "data" / "queue.json",
        "HISTORY_FILE": tmp_path / "data" / "history.json",
        "COOKIES_FILE": tmp_path / "config" / "cookies.txt",
        "ENGINE_DIR": tmp_path / "data" / "engine",
    }
    for name, value in paths.items():
        monkeypatch.setattr(cfg, name, value)
    return tmp_path


@pytest.fixture
def engine(sandbox, monkeypatch):
    engine = DownloadEngine({"download_path": str(sandbox / "downloads"), "max_concurrent_downloads": 2})
    monkeypatch.setattr(engine, "schedule", lambda: None)  # never touch the network
    return engine


def make_item(engine: DownloadEngine, **kwargs) -> DownloadItem:
    item = DownloadItem(id=kwargs.pop("id", "item-1"), url="https://example.invalid/v", **kwargs)
    engine._items[item.id] = item
    return item


def test_progress_hook_tracks_bytes_and_speed(engine):
    item = make_item(engine)
    engine._progress_hook(
        item.id,
        {
            "status": "downloading",
            "downloaded_bytes": 500,
            "total_bytes": 1000,
            "speed": 2048.0,
            "eta": 12,
            "filename": "/tmp/video.mp4.part",
        },
    )
    assert item.status == "downloading"
    assert item.progress == pytest.approx(0.5)
    assert item.total_bytes == 1000
    assert item.downloaded_bytes == 500
    assert item.speed == 2048.0
    assert item.eta == 12
    assert item.filepath.endswith(".part")

    engine._progress_hook(item.id, {"status": "finished", "filename": "/tmp/video.mp4"})
    assert item.progress == 1.0
    assert item.speed == 0.0
    assert item.filepath == "/tmp/video.mp4"


def test_progress_hook_ignores_unknown_items(engine):
    engine._progress_hook("missing", {"status": "downloading", "downloaded_bytes": 1})


def test_progress_hook_estimates_total(engine):
    item = make_item(engine)
    engine._progress_hook(
        item.id, {"status": "downloading", "downloaded_bytes": 250, "total_bytes_estimate": 1000}
    )
    assert item.total_bytes == 1000
    assert item.progress == pytest.approx(0.25)


def test_stop_flag_aborts_transfer(engine):
    item = make_item(engine)
    engine._stop_requested.add(item.id)
    with pytest.raises(DownloadCancelled):
        engine._progress_hook(item.id, {"status": "downloading", "downloaded_bytes": 1})


def test_pause_and_resume_state(engine):
    item = make_item(engine, status="queued")
    engine._pending.append(item.id)

    engine.pause(item.id)
    assert item.status == "paused"
    assert item.id not in engine._pending

    engine.resume(item.id)
    assert item.status == "queued"
    assert item.id in engine._pending


def test_queue_is_written_atomically_and_reloaded(engine, sandbox):
    make_item(engine, title="first", status="downloading")
    make_item(engine, id="item-2", title="second", status="completed", progress=1.0)
    engine.save_queue()

    assert cfg.QUEUE_FILE.exists()
    assert list(cfg.QUEUE_FILE.parent.glob("*.tmp")) == []
    payload = json.loads(cfg.QUEUE_FILE.read_text(encoding="utf-8"))
    assert {entry["id"] for entry in payload} == {"item-1", "item-2"}

    restored = DownloadEngine({"download_path": str(sandbox / "downloads")}).load_queue()
    statuses = {item.id: item.status for item in restored}
    assert statuses == {"item-1": "queued", "item-2": "completed"}


def test_corrupt_queue_file_is_ignored(sandbox):
    cfg.QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    cfg.QUEUE_FILE.write_text("{not json", encoding="utf-8")
    engine = DownloadEngine({"download_path": str(sandbox / "downloads")})
    assert engine.load_queue() == []


def test_remove_and_clear_finished(engine):
    keep = make_item(engine, status="downloading")
    gone = make_item(engine, id="item-2", status="completed")
    engine._pending.append(keep.id)

    engine.remove(gone.id)
    assert engine.get_item(gone.id) is None
    assert engine.clear_finished() == []
    assert engine.get_item(keep.id) is keep


def test_audio_options(engine):
    item = make_item(engine, audio_only=True, format_id="mp3")
    opts = engine._build_ydl_opts(item)
    assert opts["format"] == "bestaudio/best"
    keys = [pp["key"] for pp in opts["postprocessors"]]
    assert keys[0] == "FFmpegExtractAudio"
    assert opts["postprocessors"][0]["preferredcodec"] == "mp3"
    assert "writesubtitles" not in opts
    assert opts["noplaylist"] is True
    assert opts["ignoreerrors"] is False


def test_video_options_and_embed_flags(engine):
    item = make_item(engine)
    opts = engine._build_ydl_opts(item)
    assert opts["format"] == cfg.DEFAULT_FORMAT
    assert opts["writethumbnail"] is True
    keys = [pp["key"] for pp in opts["postprocessors"]]
    assert "EmbedThumbnail" in keys and "FFmpegMetadata" in keys


def test_disabling_embedded_assets_removes_postprocessors(engine):
    engine.apply_settings({"embed_metadata": False, "embed_thumbnail": False, "embed_subtitles": False})
    item = make_item(engine)
    opts = engine._build_ydl_opts(item)
    assert opts["writethumbnail"] is False
    assert "postprocessors" not in opts


def test_subtitles_are_embedded_only_when_enabled(engine):
    engine.apply_settings({"embed_subtitles": True, "subtitle_langs": ["fa"]})
    item = make_item(engine)
    opts = engine._build_ydl_opts(item)
    assert opts["writesubtitles"] is True
    assert opts["subtitleslangs"] == ["fa"]
    assert "FFmpegEmbedSubtitle" in [pp["key"] for pp in opts["postprocessors"]]


def test_apply_settings_updates_concurrency(engine):
    engine.apply_settings({"max_concurrent_downloads": 5})
    assert engine.max_concurrent == 5

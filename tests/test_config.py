"""Tests for settings persistence and theming."""

from __future__ import annotations

import json

from youtube_free import config as cfg


def test_defaults_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "CONFIG_FILE", tmp_path / "settings.json")
    settings = cfg.load_settings()
    assert settings["theme"] == cfg.DEFAULT_THEME
    assert settings["max_concurrent_downloads"] == 3


def test_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "CONFIG_FILE", tmp_path / "nested" / "settings.json")
    cfg.save_settings({"theme": "dark", "download_path": "/tmp/x", "max_concurrent_downloads": "4"})
    settings = cfg.load_settings()
    assert settings["theme"] == "dark"
    assert settings["download_path"] == "/tmp/x"
    assert settings["max_concurrent_downloads"] == 4
    assert list((tmp_path / "nested").glob("*.tmp")) == []


def test_invalid_theme_and_concurrency_are_sanitised(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"theme": "neon", "max_concurrent_downloads": "many"}))
    monkeypatch.setattr(cfg, "CONFIG_FILE", path)
    settings = cfg.load_settings()
    assert settings["theme"] == cfg.DEFAULT_THEME
    assert settings["max_concurrent_downloads"] == 3


def test_broken_json_falls_back_to_defaults(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    path.write_text("}{")
    monkeypatch.setattr(cfg, "CONFIG_FILE", path)
    assert cfg.load_settings()["theme"] == cfg.DEFAULT_THEME


def test_stylesheets_differ_between_themes():
    light = cfg.stylesheet_for("light")
    dark = cfg.stylesheet_for("dark")
    assert light != dark
    assert cfg.PALETTES["dark"]["bg"] in dark
    assert cfg.PALETTES["light"]["bg"] in light


def test_system_theme_follows_palette():
    assert cfg.palette_for("system", system_is_dark=True) == cfg.PALETTES["dark"]
    assert cfg.palette_for("system", system_is_dark=False) == cfg.PALETTES["light"]

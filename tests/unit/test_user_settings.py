# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: 1470240938@qq.com
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""Tests for global IDE settings persistence (svstudio.user_settings).

These are pure unit tests: no GUI, no network, no external tools. They use
``tmp_path`` to isolate the on-disk JSON so they never touch the real user
config directory.
"""

import importlib
import json
import os
import sys

import pytest

# Make the repo importable when run directly (mirrors other unit tests).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio import user_settings as us


@pytest.fixture
def patch_config_dir(tmp_path, monkeypatch):
    """Point ``UserSettings`` at an isolated temp dir for the duration of a test."""
    target = tmp_path / "svstudio"
    monkeypatch.setattr(us, "config_dir", lambda: str(target))
    return target


def test_defaults_when_no_file(patch_config_dir):
    s = us.UserSettings.load()
    assert s.theme == "vs-dark"
    assert s.font_size == 13
    assert s.vim_default_on is False
    assert s.default_simulator == ""
    assert s.language == "en"  # UI default language is English


def test_path_for_ends_with_settings_json(patch_config_dir):
    p = us.UserSettings.path_for()
    assert p.endswith(os.path.join("svstudio", "settings.json"))


def test_round_trip_save_load(patch_config_dir):
    s = us.UserSettings(theme="vs", font_size=16, vim_default_on=True, default_simulator="iverilog")
    saved = s.save()
    assert os.path.isfile(saved)
    loaded = us.UserSettings.load()
    assert loaded.theme == "vs"
    assert loaded.font_size == 16
    assert loaded.vim_default_on is True
    assert loaded.default_simulator == "iverilog"


def test_missing_file_returns_defaults(patch_config_dir):
    # Nothing written yet -> fresh defaults, no crash.
    assert not os.path.isfile(us.UserSettings.path_for())
    s = us.UserSettings.load()
    assert s.theme == "vs-dark" and s.font_size == 13


def test_corrupt_file_returns_defaults(patch_config_dir):
    path = us.UserSettings.path_for()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{ this is : not valid json ]")
    s = us.UserSettings.load()
    assert s.theme == "vs-dark" and s.font_size == 13


def test_apply_update_merges_fields(patch_config_dir):
    s = us.UserSettings.load()
    s.apply_update({
        "theme": "hc-black",
        "font_size": 20,
        "vim_default_on": True,
        "default_simulator": "verilator",
        "extra_ignored": "x",
    })
    assert s.theme == "hc-black"
    assert s.font_size == 20
    assert s.vim_default_on is True
    assert s.default_simulator == "verilator"
    # Unknown keys are ignored, not stored.
    assert not hasattr(s, "extra_ignored")


def test_apply_update_coerces_font_size_to_int(patch_config_dir):
    s = us.UserSettings.load()
    s.apply_update({"font_size": "18"})  # string from a form field
    assert s.font_size == 18 and isinstance(s.font_size, int)
    # Non-coercible value is left untouched.
    s.apply_update({"font_size": "abc"})
    assert s.font_size == 18


def test_apply_update_coerces_vim_flag_to_bool(patch_config_dir):
    s = us.UserSettings.load()
    s.apply_update({"vim_default_on": 1})
    assert s.vim_default_on is True
    s.apply_update({"vim_default_on": 0})
    assert s.vim_default_on is False


def test_load_coerces_font_size_int_from_json(patch_config_dir):
    path = us.UserSettings.path_for()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"version": "0.1.0", "theme": "vs", "font_size": "15", "vim_default_on": True}, fh)
    s = us.UserSettings.load()
    assert s.font_size == 15 and isinstance(s.font_size, int)


def test_to_dict_shape(patch_config_dir):
    d = us.UserSettings(theme="vs-dark", font_size=13).to_dict()
    assert set(d.keys()) >= {"version", "theme", "font_size", "vim_default_on", "default_simulator", "language"}


def test_language_round_trip_and_validation(patch_config_dir):
    s = us.UserSettings.load()
    s.apply_update({"language": "DE"})  # case-insensitive
    assert s.language == "de"
    s.save()
    assert us.UserSettings.load().language == "de"
    # Unknown languages are ignored, never persisted.
    s.apply_update({"language": "xx"})
    assert s.language == "de"


def test_corrupt_language_falls_back_to_english(patch_config_dir):
    path = us.UserSettings.path_for()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"language": "klingon"}, fh)
    assert us.UserSettings.load().language == "en"

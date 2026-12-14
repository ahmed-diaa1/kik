"""تعدد المستخدمين: عزل بيانات كل واحد في مجلده."""
from __future__ import annotations

from dataclasses import replace

import pytest

from kik import multiuser


def test_single_user_mode_by_default(settings):
    assert multiuser.enabled(settings) is False
    assert multiuser.is_allowed(settings, settings.owner_ids[0]) is True
    assert multiuser.is_allowed(settings, 999999) is False


def test_unknown_user_rejected_in_single_mode(settings):
    assert multiuser.is_allowed(settings, "abc") is False
    assert multiuser.is_allowed(settings, None) is False


def test_multiuser_allowlist(settings):
    active = replace(settings, multiuser=True, allowed_users=(555, 666))
    assert multiuser.is_allowed(active, settings.owner_ids[0]) is True
    assert multiuser.is_allowed(active, 555) is True
    assert multiuser.is_allowed(active, 777) is False


def test_allowed_ids_are_unique(settings):
    active = replace(settings, multiuser=True, allowed_users=(settings.owner_ids[0], 555))
    ids = multiuser.allowed_ids(active)
    assert len(ids) == len(set(ids))


def test_settings_for_isolates_data_dir(settings, tmp_path):
    active = replace(settings, multiuser=True, allowed_users=(555, 666))
    first = multiuser.settings_for(active, 555)
    second = multiuser.settings_for(active, 666)
    assert first.data_dir != second.data_dir
    assert "555" in str(first.data_dir) and "666" in str(second.data_dir)
    assert first.memory_dir != second.memory_dir


def test_settings_for_returns_base_in_single_mode(settings):
    assert multiuser.settings_for(settings, 555) is settings


def test_memory_is_separate_per_user(settings):
    from kik.life_memory import LifeMemory

    active = replace(settings, multiuser=True, allowed_users=(555, 666))
    first = multiuser.settings_for(active, 555)
    second = multiuser.settings_for(active, 666)
    first.ensure_dirs()
    second.ensure_dirs()
    LifeMemory(first).add("life", "ملاحظة المستخدم الأول")
    LifeMemory(second).add("life", "ملاحظة المستخدم التاني")
    assert all("الأول" not in entry.text for entry in LifeMemory(second).all())
    assert all("التاني" not in entry.text for entry in LifeMemory(first).all())


def test_ledger_is_separate_per_user(settings):
    from kik.ledger_book import book

    active = replace(settings, multiuser=True, allowed_users=(555, 666))
    first = multiuser.settings_for(active, 555)
    second = multiuser.settings_for(active, 666)
    book(first).add("sale", "بند", amount=100)
    assert book(second).totals()["revenue"] == 0


def test_user_dir_sanitizes_ids(settings):
    active = replace(settings, multiuser=True, allowed_users=(555,))
    folder = multiuser.user_dir(active, "../../etc")
    assert "etc" in folder.name and ".." not in folder.name


def test_format_users_single_mode(settings):
    assert "مستخدم واحد" in multiuser.format_users(settings)


def test_format_users_multiuser(settings):
    active = replace(settings, multiuser=True, allowed_users=(555,))
    text = multiuser.format_users(active)
    assert "555" in text and "مستخدمين مسموحين" in text


def test_isolation_report(settings):
    active = replace(settings, multiuser=True, allowed_users=(555, 666))
    assert "عزل سليم" in multiuser.isolation_report(active)


def test_cli_users(settings, capsys):
    from kik.cli import cmd_users

    assert cmd_users(settings) == 0
    assert "مستخدم واحد" in capsys.readouterr().out

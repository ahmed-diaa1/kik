from __future__ import annotations

import pytest

from kik.paths import PathBlocked, is_secret_path, safe_join


def test_safe_join_normal(tmp_path):
    assert safe_join(tmp_path, "notes/a.txt") == (tmp_path / "notes/a.txt").resolve()


def test_safe_join_root(tmp_path):
    assert safe_join(tmp_path, ".") == tmp_path.resolve()


def test_traversal_blocked(tmp_path):
    with pytest.raises(PathBlocked):
        safe_join(tmp_path, "../outside.txt")
    with pytest.raises(PathBlocked):
        safe_join(tmp_path, "a/../../outside.txt")


def test_absolute_blocked(tmp_path):
    with pytest.raises(PathBlocked):
        safe_join(tmp_path, "/etc/passwd")


@pytest.mark.parametrize("name", [".env", ".env.local", "id_rsa", "server.pem", ".ssh/config"])
def test_secrets_blocked(tmp_path, name):
    assert is_secret_path(name)
    with pytest.raises(PathBlocked):
        safe_join(tmp_path, name)


def test_windows_separators(tmp_path):
    assert safe_join(tmp_path, "a\\b.txt") == (tmp_path / "a/b.txt").resolve()

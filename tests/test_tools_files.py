from __future__ import annotations

from kik.paths import safe_join


def test_write_then_read(call_tool, settings):
    assert "اتكتب" in call_tool("write_file", path="notes/a.txt", content="سطر أول\nسطر تاني")
    body = call_tool("read_file", path="notes/a.txt")
    assert "سطر أول" in body
    assert (settings.workspace_dir / "notes/a.txt").exists()


def test_list_files(call_tool):
    call_tool("write_file", path="x.txt", content="hi")
    listing = call_tool("list_files", subdir=".")
    assert "x.txt" in listing


def test_read_missing(call_tool):
    assert "مفيش ملف" in call_tool("read_file", path="nope.txt")


def test_write_outside_workspace_blocked(call_tool):
    result = call_tool("write_file", path="../escape.txt", content="x")
    assert "مرفوض" in result


def test_write_secret_blocked(call_tool):
    assert "مرفوض" in call_tool("write_file", path=".env", content="KEY=1")


def test_delete_file(call_tool, settings):
    call_tool("write_file", path="tmp.txt", content="x")
    assert "اتمسح" in call_tool("delete_file", path="tmp.txt")
    assert not (settings.workspace_dir / "tmp.txt").exists()


def test_delete_refuses_root(call_tool):
    assert "مش همسح" in call_tool("delete_file", path=".")


def test_safe_join_used_by_tool(settings):
    target = safe_join(settings.workspace_dir, "deep/dir/file.txt")
    assert settings.workspace_dir.resolve() in target.parents

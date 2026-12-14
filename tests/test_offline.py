"""الوضع الأوفلاين: الحالة، الطابور، اختيار الموديل، وسطر "مين رد"."""
from __future__ import annotations

from dataclasses import replace

import pytest

from kik import offline
from kik.model_choice import OfflineError, choose, label_for, local_model_name
from kik.offline import (
    OfflineQueue,
    capabilities,
    defer,
    defer_if_offline,
    format_queue,
    is_online,
    local_model_ready,
    reset_cache,
    summary,
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("KIK_OFFLINE", raising=False)
    reset_cache()
    yield
    reset_cache()


# ---------------- الحالة ----------------
def test_manual_offline_switch(monkeypatch):
    monkeypatch.setenv("KIK_OFFLINE", "1")
    state = is_online()
    assert state.online is False and state.manual is True
    assert "KIK_OFFLINE" in state.reason


def test_probe_cached_until_forced():
    calls = {"n": 0}

    def probe():
        calls["n"] += 1
        return True

    assert is_online(probe=probe).online is True
    assert is_online(probe=probe).online is True
    assert calls["n"] == 1
    is_online(force=True, probe=probe)
    assert calls["n"] == 2


def test_probe_error_means_offline():
    def probe():
        raise OSError("الشبكة واقعة")

    state = is_online(probe=probe)
    assert state.online is False
    assert state.reason


def test_online_by_default_in_tests(settings):
    assert is_online(settings).online is True


# ---------------- الطابور ----------------
def test_queue_add_and_pending(tmp_path):
    queue = OfflineQueue(tmp_path / "offline.sqlite")
    item_id = queue.add("scout", {}, "كشّاف مستني")
    items = queue.pending()
    assert queue.count() == 1
    assert items[0].id == item_id and items[0].kind == "scout"


def test_queue_drain_success(tmp_path):
    queue = OfflineQueue(tmp_path / "offline.sqlite")
    queue.add("inbox", {"prompt": "رسالة"})
    finished, messages = queue.drain({"inbox": lambda payload: (True, "تمام")})
    assert finished == 1 and queue.count() == 0
    assert messages


def test_queue_drain_failure_keeps_item(tmp_path):
    queue = OfflineQueue(tmp_path / "offline.sqlite")
    queue.add("scout", {})
    finished, _ = queue.drain({"scout": lambda payload: (False, "لسه واقف")})
    assert finished == 0
    item = queue.pending()[0]
    assert item.attempts == 1 and "لسه واقف" in item.last_error


def test_queue_unknown_kind_is_reported(tmp_path):
    queue = OfflineQueue(tmp_path / "offline.sqlite")
    queue.add("حاجة-غريبة", {})
    finished, messages = queue.drain({})
    assert finished == 0 and "مفيش معالج" in messages[0]


def test_defer_if_offline_when_offline(settings, monkeypatch):
    monkeypatch.setattr("kik.offline._probe", lambda timeout=0.6: False)
    reset_cache()
    assert defer_if_offline(settings, "scout", {}, "مستني النت") is True
    assert OfflineQueue(offline.queue_path(settings)).count() == 1


def test_defer_if_offline_when_online(settings):
    assert defer_if_offline(settings, "scout", {}, "") is False
    assert OfflineQueue(offline.queue_path(settings)).count() == 0


def test_format_queue_lists_items(settings):
    defer(settings, "scout", {}, "كشّاف")
    text = format_queue(settings)
    assert "scout" in text and "كشّاف" in text


def test_format_queue_empty(settings):
    assert "فاضي" in format_queue(settings)


# ---------------- الإمكانيات ----------------
def test_capabilities_always_include_memory(settings):
    rows = dict((name, ok) for name, ok, _ in capabilities(settings))
    assert rows["الذاكرة والملفات"] is True


def test_capabilities_mark_web_as_needing_net(settings, monkeypatch):
    monkeypatch.setattr("kik.offline._probe", lambda timeout=0.6: False)
    reset_cache()
    rows = dict((name, ok) for name, ok, _ in capabilities(settings))
    assert rows["البحث في الويب"] is False


def test_summary_mentions_queue(settings):
    defer(settings, "scout", {}, "كشّاف")
    text = summary(settings)
    assert "الوضع" not in text  # مفيش عنوان زيادة
    assert "الطابور" in text


def test_local_model_ready_reports_missing(settings, monkeypatch):
    monkeypatch.setattr("kik.offline.port_open", lambda host, port, timeout=0.4: False)
    ok, note = local_model_ready(settings)
    assert ok is False and "Ollama" in note


# ---------------- اختيار الموديل ----------------
def test_choose_stub_returns_stub(settings):
    choice = choose(settings, online=False, local_ready=False)
    assert choice.model == "stub"


def test_choose_cloud_when_online(settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    cloud = replace(settings, model="google:gemini-flash-latest")
    choice = choose(cloud, online=True, local_ready=False)
    assert choice.model == "google:gemini-flash-latest" and choice.local is False


def test_choose_local_when_offline(settings):
    cloud = replace(settings, model="google:gemini-flash-latest", local_model="ollama:qwen2.5:3b")
    choice = choose(cloud, online=False, local_ready=True)
    assert choice.local is True and choice.model == "ollama:qwen2.5:3b"
    assert "أوفلاين" in choice.note or "المحلي" in choice.note


def test_choose_raises_when_nothing_available(settings):
    cloud = replace(settings, model="google:gemini-flash-latest")
    with pytest.raises(OfflineError) as exc:
        choose(cloud, online=False, local_ready=False)
    assert "Ollama" in str(exc.value)


def test_choose_prefers_local_when_asked(settings):
    local = replace(settings, model="google:gemini-flash-latest", model_preference="local")
    choice = choose(local, online=True, local_ready=True)
    assert choice.local is True and choice.forced is True


def test_choose_cloud_preference_falls_back_to_local(settings):
    cloud = replace(settings, model="google:gemini-flash-latest", model_preference="cloud")
    choice = choose(cloud, online=False, local_ready=True)
    assert choice.local is True and choice.note


def test_weak_laptop_uses_small_model(settings):
    weak = replace(settings, weak_laptop=True)
    assert local_model_name(weak) == weak.local_model_small
    assert local_model_name(settings) == settings.local_model


def test_label_for_marks_local_and_cloud(settings):
    assert "محلي" in label_for("ollama:qwen2.5:3b", settings)
    assert "سحابي" in label_for("google:gemini-flash-latest", settings)
    assert "stub" in label_for("stub", settings)


# ---------------- سطر "مين رد" ----------------
def test_model_footer_shows_model(settings):
    from kik.runner import TurnResult, with_model_footer

    result = TurnResult(
        output="أهلاً",
        quality="",
        route="general",
        reason="",
        model="ollama:qwen2.5:3b",
        attempts=[],
        usage="",
        messages=[],
        label=label_for("ollama:qwen2.5:3b", settings),
        model_note="مفيش نت",
    )
    text = with_model_footer("أهلاً", result, settings)
    assert text.startswith("أهلاً")
    assert "الموديل" in text and "محلي" in text


def test_model_footer_can_be_switched_off(settings):
    from kik.runner import TurnResult, with_model_footer

    quiet = replace(settings, show_model=False)
    result = TurnResult(
        output="أهلاً", quality="", route="general", reason="", model="stub",
        attempts=[], usage="", messages=[], label="stub", model_note="",
    )
    assert with_model_footer("أهلاً", result, quiet) == "أهلاً"


# ---------------- الأدوات بتقول "محتاج نت" ----------------
def test_web_search_says_no_net(settings, call_tool, monkeypatch):
    monkeypatch.setattr("kik.offline._probe", lambda timeout=0.6: False)
    reset_cache()
    answer = call_tool("web_search", allow_web=True, query="أي حاجة")
    assert "مفيش نت" in answer


def test_fetch_url_says_no_net(settings, call_tool, monkeypatch):
    monkeypatch.setattr("kik.offline._probe", lambda timeout=0.6: False)
    reset_cache()
    answer = call_tool("fetch_url", allow_web=True, url="https://example.com")
    assert "مفيش نت" in answer

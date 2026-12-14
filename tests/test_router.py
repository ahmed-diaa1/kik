from __future__ import annotations

import json
from dataclasses import replace

import pytest

from kik.router import (
    DEFAULT_ROUTES,
    Router,
    RouterError,
    classify,
    load_routes,
    split_route,
)


def test_classify_code():
    route, reason = classify("فيه خطأ في الكود بتاعي، عايز أفهم الـ traceback")
    assert route == "code" and reason


def test_classify_code_beats_writing():
    """'اكتب دالة' المفروض تروح للكود، مش للكتابة."""
    assert classify("اكتب دالة بايثون تقرا ملف")[0] == "code"


def test_classify_writing():
    assert classify("اكتبلي تقرير قصير عن الشبكات")[0] == "writing"


def test_classify_long_by_keywords():
    assert classify("لخص الملف ده")[0] == "long"


def test_classify_long_by_size():
    assert classify("ا" * 4500)[0] == "long"


def test_classify_default_chat():
    assert classify("إزيك يا كيك")[0] == "general"


def test_classify_empty():
    route, reason = classify("")
    assert route == "general" and reason


def test_classify_forced():
    route, reason = classify("أي كلام", forced="writing")
    assert route == "writing" and "حددت" in reason


def test_split_route_prefix():
    forced, body = split_route("#code اعمل سكريبت")
    assert forced == "code" and body == "اعمل سكريبت"


def test_split_route_no_prefix():
    forced, body = split_route("اعمل سكريبت")
    assert forced is None and body == "اعمل سكريبت"


def test_load_routes_missing_file(tmp_path):
    routes, error = load_routes(tmp_path / "nope.json")
    assert routes == DEFAULT_ROUTES and error == ""


def test_load_routes_broken_json(tmp_path):
    path = tmp_path / "routes.json"
    path.write_text("{ not json", encoding="utf-8")
    routes, error = load_routes(path)
    assert routes == DEFAULT_ROUTES and "مش مقروء" in error


def test_load_routes_valid(tmp_path):
    path = tmp_path / "routes.json"
    path.write_text(
        json.dumps(
            {"routes": {"code": {"model": "deepseek:deepseek-chat", "fallback": ["openai:gpt-4o-mini"]}}}
        ),
        encoding="utf-8",
    )
    routes, error = load_routes(path)
    assert error == ""
    assert routes["code"]["model"] == "deepseek:deepseek-chat"
    assert routes["code"]["fallback"] == ["openai:gpt-4o-mini"]


def test_load_routes_skips_broken_entries(tmp_path):
    path = tmp_path / "routes.json"
    path.write_text(
        json.dumps({"routes": {"code": {"model": "deepseek:deepseek-chat"}, "bad": "x"}}),
        encoding="utf-8",
    )
    routes, _ = load_routes(path)
    assert "code" in routes and "bad" not in routes


def _router(settings, routes=None, available=None, builder=None):
    return Router(
        settings,
        routes=routes
        or {
            "writing": {"model": "a:one", "fallback": ["b:two", "c:three"]},
            "general": {"model": "b:two", "fallback": []},
            "long": {"model": "b:two", "fallback": []},
            "code": {"model": "c:three", "fallback": []},
        },
        available=available or (lambda name: True),
        builder=builder or (lambda name: name),
        enabled=True,
    )


def test_plan_uses_primary_first(settings):
    plan = _router(settings).plan("اكتبلي تقرير")
    assert plan.route == "writing"
    assert plan.models[0] == "a:one"
    assert plan.models[1] == "b:two"


def test_plan_skips_unavailable_provider(settings):
    plan = _router(settings, available=lambda name: name != "a:one").plan("اكتبلي تقرير")
    assert plan.models[0] == "b:two"
    assert ("a:one", "المفتاح مش موجود") in plan.skipped


def test_plan_falls_back_to_other_routes_when_route_empty(settings):
    """لو مسار الكود كله مش متاح، بيدور على أي موديل متاح في مسار تاني."""
    plan = _router(
        settings,
        routes={
            "writing": {"model": "a:one", "fallback": []},
            "general": {"model": "b:two", "fallback": []},
            "long": {"model": "b:two", "fallback": []},
            "code": {"model": "c:three", "fallback": []},
        },
        available=lambda name: name == "b:two",
    ).plan("فيه باج في الكود")
    assert plan.route == "code"
    assert plan.models == ["b:two"]


def test_plan_no_models_raises(settings):
    """لو مفيش أي مفتاح و AGENT_MODEL مش stub، لازم يقول بوضوح."""
    real = replace(settings, model="google:gemini-flash-latest")
    router = _router(real, available=lambda name: False)
    with pytest.raises(RouterError) as caught:
        router.plan("أي حاجة")
    assert "مفتاح" in str(caught.value)


def test_plan_stub_when_env_model_is_stub(settings):
    """لو AGENT_MODEL=stub، الراوتر بيشتغل بالموديل الوهمي بدل ما يقع."""
    router = _router(settings, available=lambda name: False)
    plan = router.plan("أي حاجة")
    assert plan.models == ["stub"]


def test_build_is_cached(settings):
    calls = []

    def builder(name):
        calls.append(name)
        return name

    router = _router(settings, builder=builder)
    router.build("a:one")
    router.build("a:one")
    assert calls == ["a:one"]


def test_table_lists_routes(settings):
    text = _router(settings).table()
    for name in ("writing", "general", "long", "code"):
        assert name in text


def test_plan_dedupes_chain(settings):
    plan = _router(
        settings,
        routes={"writing": {"model": "a:one", "fallback": ["a:one", "b:two"]}},
    ).plan("اكتبلي تقرير")
    assert plan.models == ["a:one", "b:two"]


def test_routes_path_from_settings(settings):
    assert settings.routes_path.name == "routes.json"
    custom = replace(settings, routes_file="/tmp/x.json")
    assert str(custom.routes_path) == "/tmp/x.json"

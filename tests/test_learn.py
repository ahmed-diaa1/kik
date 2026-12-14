"""التعلّم الذاتي: مهارة جديدة في _pending، ومن غير ما يلمس أي مهارة موجودة."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kik.learn import (
    approve,
    learn_topic,
    list_pending,
    pending_dir,
    reject,
    skills_dir,
    slugify,
    write_learned,
)

BODY = "## خطوات\n" + "\n".join(f"{index}. خطوة عملية رقم {index} في الموضوع ده." for index in range(1, 8))


def test_slugify_handles_arabic():
    assert slugify("SOC lab من الصفر") == "soc-lab"
    assert slugify("!!!").startswith("skill-")


def test_new_skill_lands_in_pending(settings):
    learned = write_learned(settings, "arabic seo", BODY)
    assert learned.status == "pending"
    assert learned.path.parent == pending_dir(settings)
    assert learned.path.exists()
    text = learned.path.read_text(encoding="utf-8")
    assert "learned:" in text and "name: arabic-seo" in text


def test_short_summary_rejected(settings):
    with pytest.raises(ValueError):
        write_learned(settings, "topic", "قصير")


def test_existing_skill_is_never_overwritten(settings):
    skills_dir(settings).mkdir(parents=True, exist_ok=True)
    original = skills_dir(settings) / "seo.md"
    original.write_text("---\nname: seo\ntitle: قديمة\nwhen: دايماً\n---\n\n# القديمة\nمهم.\n", encoding="utf-8")
    learned = write_learned(settings, "seo", BODY)
    assert learned.status == "replaced-by-pending"
    assert "القديمة" in original.read_text(encoding="utf-8")
    assert learned.path != original


def test_approve_moves_into_skills(settings):
    learned = write_learned(settings, "networking", BODY)
    ok, message = approve(settings, learned.name)
    assert ok is True and "اتفعّلت" in message
    assert (skills_dir(settings) / f"{learned.name}.md").exists()
    assert not learned.path.exists()


def test_reject_removes(settings):
    learned = write_learned(settings, "temp", BODY)
    ok, _ = reject(settings, learned.name)
    assert ok is True and not learned.path.exists()
    assert list_pending(settings) == []


def test_approve_unknown(settings):
    ok, message = approve(settings, "nope")
    assert ok is False and "مفيش" in message


def test_learn_topic_uses_injected_agent(settings):
    class FakeAgent:
        def run_sync(self, prompt, deps=None):
            assert "اتعلم الموضوع" in prompt
            return SimpleNamespace(output=BODY)

    learned = learn_topic(settings, "kubernetes basics", deps=object(), build_agent=lambda: FakeAgent())
    assert learned.path.exists() and learned.status == "pending"


def test_learned_skill_is_loadable(settings):
    from kik.skills import parse_skill

    learned = write_learned(settings, "soc detection", BODY)
    skill = parse_skill(learned.path, "personal")
    assert skill.name == "soc-detection"
    assert "خطوات" in skill.body


def test_learn_never_touches_prompts_or_shipped_skills(settings):
    prompts = Path(settings.repo_root) / "prompts"
    before = {path.name: path.read_text(encoding="utf-8") for path in prompts.glob("*.md")}
    write_learned(settings, "anything", BODY)
    after = {path.name: path.read_text(encoding="utf-8") for path in prompts.glob("*.md")}
    assert before == after
    shipped = Path(settings.repo_root) / "skills"
    assert not any("anything" in path.name for path in shipped.glob("*.md"))


def test_learn_tools_registered(settings):
    from kik.agent_factory import build_deps
    from kik.tools.learn_tools import register_learn_tools

    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    register_learn_tools(FakeAgent())
    deps = build_deps(settings, with_scheduler=False)
    out = captured["pending_skills"](SimpleNamespace(deps=deps))
    assert isinstance(out, str)

"""اختبارات فحص الشكل: قالب ولا شغل مخصوص للطلب."""
from __future__ import annotations

from dataclasses import replace

from kik.quality import QualityGuard, rewrite_prompt

TEMPLATED = (
    "في هذا المقال سوف نتحدث عن أهمية الذكاء الاصطناعي. "
    "الذكاء الاصطناعي مهم جدا في عالم اليوم. "
    "الذكاء الاصطناعي يساعد الشركات على النمو. "
    "الذكاء الاصطناعي يوفر الوقت والجهد. "
    "الذكاء الاصطناعي يفتح مجالات جديدة للعمل. "
    "الذكاء الاصطناعي يحسن جودة الخدمات. "
    "الذكاء الاصطناعي يقلل الأخطاء البشرية. "
    "الذكاء الاصطناعي يساعد في تحليل البيانات الكبيرة. "
    "الذكاء الاصطناعي يطور أدوات التعليم الحديثة. "
    "في الختام، الذكاء الاصطناعي مفيد للجميع."
)

CONCRETE = (
    "الملف اتحفظ في data/workspace/report.md وحجمه 12 كيلوبايت، وفيه 3 جداول. "
    "جربته على 4 عينات من بياناتك، وواحد بس طلع فيه عمود فاضي. "
    "لو عايز، أصلح العمود ده وأعيد التصدير."
)


def test_templated_sample_is_long_enough_for_the_gate():
    from kik.runner import QUALITY_MIN_CHARS

    assert len(TEMPLATED) >= QUALITY_MIN_CHARS


def test_templated_text_is_flagged():
    issues = QualityGuard().check(TEMPLATED)
    joined = " | ".join(issues)
    assert "عبارة مستهلكة" in joined
    assert "قالب" in joined


def test_concrete_text_passes():
    assert QualityGuard().check(CONCRETE) == []


def test_long_text_without_specifics_is_flagged():
    vague = "الكلام ده مهم جدا وشامل ومتكامل ومتنوع ومتميز. " * 12
    issues = QualityGuard().check(vague)
    assert any("تفصيلة" in issue or "عام" in issue for issue in issues)


def test_repeated_opening_is_flagged(tmp_path):
    guard = QualityGuard(tmp_path / "outputs.jsonl")
    guard.remember(CONCRETE)
    again = CONCRETE + " وبعد كده جربت تاني وطلع نفس النتيجة."
    issues = guard.check(again)
    assert any("نفس بداية" in issue for issue in issues)


def test_guard_remembers_openings(tmp_path):
    guard = QualityGuard(tmp_path / "outputs.jsonl")
    guard.remember("أول حاجة: الملف اتحفظ")
    assert guard.recent_openings()


def test_empty_text_passes():
    assert QualityGuard().check("") == []


def test_rewrite_prompt_carries_issues():
    prompt = rewrite_prompt(TEMPLATED, ["فيه عبارة مستهلكة: في الختام"])
    assert "فيه عبارة مستهلكة" in prompt
    assert "أعد كتابة" in prompt


def test_runner_replaces_a_templated_answer(settings):
    """الفحص مش كلام في برومبت: الرد القالبي بيتبدّل قبل التسليم."""
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps
    from kik.runner import quality_pass

    def script(messages, info):
        asked = " ".join(
            str(part.content)
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, UserPromptPart)
        )
        if "أعد كتابة الرد" in asked:
            return ModelResponse(parts=[TextPart(CONCRETE)])
        return ModelResponse(parts=[TextPart(TEMPLATED)])

    model = FunctionModel(script)
    deps = build_deps(settings, with_scheduler=False)
    agent = build_agent(settings, model=model)
    result = agent.run_sync("اكتبلي حاجة عن الذكاء الاصطناعي", deps=replace(deps, chat_id="q"))

    final, note = quality_pass(agent, deps, str(result.output), result, model)
    assert final == CONCRETE
    assert "عدّلت الشكل" in note


def test_runner_gate_can_be_switched_off(settings):
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps
    from kik.runner import quality_pass

    model = FunctionModel(lambda messages, info: ModelResponse(parts=[TextPart(TEMPLATED)]))
    deps = build_deps(settings, with_scheduler=False)
    deps.settings = replace(deps.settings, quality_gate=False)
    agent = build_agent(settings, model=model)
    result = agent.run_sync("اكتب", deps=replace(deps, chat_id="q"))
    final, note = quality_pass(agent, deps, str(result.output), result, model)
    assert final == TEMPLATED
    assert note == ""


def test_short_answers_skip_the_gate(settings):
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps
    from kik.runner import quality_pass

    short = "تمام، عملتها."
    model = FunctionModel(lambda messages, info: ModelResponse(parts=[TextPart(short)]))
    deps = build_deps(settings, with_scheduler=False)
    agent = build_agent(settings, model=model)
    result = agent.run_sync("اعملها", deps=replace(deps, chat_id="q"))
    final, note = quality_pass(agent, deps, short, result, model)
    assert final == short and note == ""


FIELD_Q = "اشرحلي ازاي الـ DNS resolver بيشتغل في الشبكة"
GENERIC = (
    "الـ DNS هو عبارة عن نظام بتربط فيه الأسماء بالعناوين. "
    "النظام ده مهم جدا وبيستخدم في كل حاجة تقريبا على الإنترنت. "
    "وهو من أهم الأجزاء في أي شبكة حديثة."
)
DEEP = (
    "الـ DNS resolver بيسأل سيرفرات بالترتيب: root ثم TLD ثم الـ authoritative. "
    "المصطلح: recursive resolver + cache. المقايضة: الكاش بيقلل الـ latency "
    "(من ~80ms لـ ~5ms) بس بيخلي التحديث متأخر لحد TTL. بيكسر لما الـ TTL "
    "طويل والـ IP اتغير. مثال: غيّرت A record ومحصلش انتشار لـ 30 دقيقة."
)


def test_generic_field_answer_is_flagged():
    issues = QualityGuard().check(GENERIC, FIELD_Q)
    assert any("عام" in issue for issue in issues)


def test_deep_field_answer_passes():
    assert QualityGuard().check(DEEP, FIELD_Q) == []


def test_non_field_question_not_flagged():
    assert QualityGuard().check(GENERIC, "ازيك عامل ايه") == []

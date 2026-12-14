from __future__ import annotations

from dataclasses import replace

from kik.agent_factory import build_agent, build_deps
from kik.dryrun import scripted_model, smoke

EXPECTED_TOOLS = {
    "list_files",
    "read_file",
    "write_file",
    "delete_file",
    "fetch_url",
    "web_search",
    "remember",
    "recall",
    "memory_index",
    "schedule_job",
    "list_jobs",
    "cancel_job",
    "propose_self_edit",
    "run_self_edit_gate",
    "list_self_edits",
    "show_self_edit",
    # المرحلة التانية
    "google_status",
    "gmail_search",
    "gmail_read",
    "gmail_draft",
    "gmail_send",
    "calendar_list",
    "calendar_create_event",
    "drive_list",
    "drive_download",
    "generate_image",
    "request_purchase",
    "list_pending_actions",
    # المرحلة الرابعة: كيك عن نفسه
    "self_note",
    "read_self_model",
    "promise",
    "promises_list",
    "promise_done",
    "promise_drop",
    "my_stats",
    "save_weekly_review",
    # المرحلة الخامسة: صوت صاحبه
    "recent_user_messages",
    "learn_style",
    # المرحلة السادسة: حواس محلية
    "take_photo",
    "look_through_camera",
    "ask_about_image",
    "edit_image",
    "edit_image_ai",
    "make_video",
    "make_video_from_prompt",
    "find_real_image",
    # المرحلة السابعة: الكشّاف والبحث والفحص
    "scout_github",
    "research_sources",
    "check_my_output",
    # المرحلة التامنة: الاجتماعات
    "join_meeting",
    "meeting_status",
    "stop_meeting",
    "meeting_summary",
    # المرحلة التاسعة: ملخص الفيديو
    "summarize_video",
    # المرحلة التاسعة: بوابة الكورس
    "lms_add_portal",
    "lms_login",
    "lms_deadlines",
    "lms_download",
    "lms_upload",
    # المرحلة العاشرة: النشر المجدول
    "publish_add",
    "publish_week",
    "publish_queue",
    "publish_cancel",
    "publish_edit",
    # المرحلة 11: الترجمة الفورية
    "interpreter_turn",
    "interpreter_pin_term",
    "interpreter_transcript",
    "interpreter_from_meeting",
    # المرحلة 12: سؤال وجواب على الاجتماعات
    "ask_meetings",
    # الدروس
    "add_lesson",
    # الصوت الشخصي
    "voice_profile",
    "speak_in_my_voice",
    "voice_profile_status",
    "speak_as_owner_in_meeting",
    # الذاكرة
    "remember_life",
    "remember_task",
    "recall_memory",
    "memory_browser",
    "memory_correct",
    "memory_forget",
}


def test_all_tools_registered(settings):
    agent = build_agent(settings, model=scripted_model(False))
    toolset = agent._function_toolset  # noqa: SLF001 - للاختبار بس
    assert EXPECTED_TOOLS.issubset(set(toolset.tools.keys()))


def test_instructions_include_memory_and_time(settings):
    from pydantic_ai import RunContext

    deps = build_deps(settings, with_scheduler=False)
    deps.memory.remember("صاحب الحساب طالب سيبر سكيورتي")
    ctx = RunContext(deps=deps, model=None, usage=None)  # type: ignore[arg-type]
    from kik.agent_factory import build_instructions

    text = build_instructions(ctx)
    assert "صاحب الحساب طالب سيبر سكيورتي" in text
    assert "Africa/Cairo" in text


def test_scripted_run_writes_memory_and_schedules(settings):
    deps = build_deps(settings)
    deps.scheduler.start()
    try:
        agent = build_agent(settings, model=scripted_model(False))
        result = agent.run_sync("جرب", deps=replace(deps, chat_id="test"))
        assert "خلصت التجربة" in str(result.output)
        assert deps.memory.stats()["notes"] >= 1
        assert deps.scheduler.list()
    finally:
        deps.scheduler.shutdown()


def test_smoke_passes(settings):
    ok, detail = smoke(settings)
    assert ok, detail


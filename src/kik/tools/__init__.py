"""تسجيل كل الأدوات على الوكيل. أي أداة جديدة بتتضاف هنا."""
from __future__ import annotations

from .approvals_tools import register_approval_tools
from .book_tools import register_book_tools
from .competitor_tools import register_competitor_tools
from .completion_tools import register_completion_tools
from .device_tools import register_device_tools
from .doc_tools import register_doc_tools
from .files import register_files_tools
from .google_tools import register_google_tools
from .local_media_tools import register_local_media_tools
from .media_tools import register_media_tools
from .interpreter_tools import register_interpreter_tools
from .lessons_tools import register_lessons_tools
from .life_memory_tools import register_life_memory_tools
from .lms_tools import register_lms_tools
from .meeting_qa_tools import register_meeting_qa_tools
from .meeting_tools import register_meeting_tools
from .memory_tools import register_memory_tools
from .publish_tools import register_publish_tools
from .purchase_tools import register_purchase_tools
from .profession_tools import register_profession_tools
from .quality_tools import register_quality_tools
from .scout_tools import register_scout_tools
from .schedule_tools import register_schedule_tools
from .office_tools import register_office_tools
from .self_tools import register_self_tools
from .spend_tools import register_spend_tools
from .study_tools import register_study_tools
from .teach_tools import register_teach_tools
from .tech_tools import register_tech_tools
from .timetable_tools import register_timetable_tools
from .undo_tools import register_undo_tools
from .voice_clone_tools import register_voice_clone_tools
from .voice_tools import register_voice_tools
from .selfdev_tools import register_selfdev_tools
from .design_tools import register_design_tools
from .source_tools import register_source_tools
from .web import register_web_tools

__all__ = [
    "register_book_tools",
    "register_competitor_tools",
    "register_completion_tools",
    "register_device_tools",
    "register_doc_tools",
    "register_files_tools",
    "register_google_tools",
    "register_media_tools",
    "register_local_media_tools",
    "register_interpreter_tools",
    "register_lessons_tools",
    "register_life_memory_tools",
    "register_lms_tools",
    "register_meeting_qa_tools",
    "register_meeting_tools",
    "register_memory_tools",
    "register_publish_tools",
    "register_purchase_tools",
    "register_profession_tools",
    "register_quality_tools",
    "register_scout_tools",
    "register_approval_tools",
    "register_schedule_tools",
    "register_office_tools",
    "register_self_tools",
    "register_spend_tools",
    "register_study_tools",
    "register_teach_tools",
    "register_tech_tools",
    "register_timetable_tools",
    "register_undo_tools",
    "register_voice_clone_tools",
    "register_voice_tools",
    "register_selfdev_tools",
    "register_design_tools",
    "register_source_tools",
    "register_web_tools",
    "register_all",
]


def register_all(agent) -> None:
    from .skills_tools import register_skills_tools

    register_skills_tools(agent)
    register_completion_tools(agent)
    register_design_tools(agent)
    from .notify_tools import register_notify_tools

    register_notify_tools(agent)
    from .followup_tools import register_followup_tools

    register_followup_tools(agent)
    from .learn_tools import register_learn_tools

    register_learn_tools(agent)
    register_doc_tools(agent)
    register_office_tools(agent)
    register_timetable_tools(agent)
    register_study_tools(agent)
    register_device_tools(agent)
    register_spend_tools(agent)
    register_book_tools(agent)
    register_profession_tools(agent)
    register_competitor_tools(agent)
    register_undo_tools(agent)
    register_teach_tools(agent)
    register_tech_tools(agent)
    register_files_tools(agent)
    register_web_tools(agent)
    register_interpreter_tools(agent)
    register_lessons_tools(agent)
    register_life_memory_tools(agent)
    register_lms_tools(agent)
    register_meeting_qa_tools(agent)
    register_meeting_tools(agent)
    register_memory_tools(agent)
    register_schedule_tools(agent)
    register_self_tools(agent)
    register_voice_clone_tools(agent)
    register_voice_tools(agent)
    register_google_tools(agent)
    register_media_tools(agent)
    register_local_media_tools(agent)
    register_publish_tools(agent)
    register_purchase_tools(agent)
    register_quality_tools(agent)
    register_scout_tools(agent)
    register_approval_tools(agent)
    register_selfdev_tools(agent)
    register_source_tools(agent)


def register_minimal(agent) -> None:
    """أدوات السؤال البسيط: ذاكرة، ويب، مهارات، تنبيه، متابعة. من غير ملفات ولا وسائط."""
    from .followup_tools import register_followup_tools
    from .learn_tools import register_learn_tools
    from .memory_tools import register_memory_tools
    from .notify_tools import register_notify_tools
    from .skills_tools import register_skills_tools
    from .source_tools import register_source_tools
    from .web import register_web_tools

    register_memory_tools(agent)
    register_web_tools(agent)
    register_skills_tools(agent)
    register_completion_tools(agent)
    register_notify_tools(agent)
    register_followup_tools(agent)
    register_learn_tools(agent)
    register_source_tools(agent)

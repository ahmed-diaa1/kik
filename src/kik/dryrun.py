"""موديل وهمي بيلعب سيناريو كامل من غير أي مفتاح API ولا نت.

ده اللي بيخلي المشروع "متأكد إنه شغال" قبل ما صاحبه يحط مفتاحه:
الأدوات، الذاكرة، المجدول، جوجل (بنسخة وهمية)، الصور (بنسخة وهمية)،
الإجراءات اللي مستنية موافقة، الراوتر مع تبديل موديل، وبوابة التعديل الذاتي.
"""
from __future__ import annotations

import re
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from .router import Router
from .runner import format_turns, run_turn
from .stubs import make_stub_model

EDIT_ID = re.compile(r"edit-[0-9a-f]{8}")

ROUTE_NAMES = ("writing", "general", "long", "code")

# مسارات التجربة: الأول بيفشل عمدًا، والتاني بيرد
DRY_ROUTES: dict[str, dict[str, Any]] = {
    "writing": {"model": "stub-fail:writing", "fallback": ["stub-ok:writing"]},
    "general": {"model": "stub-ok:general", "fallback": []},
    "long": {"model": "stub-ok:long", "fallback": []},
    "code": {"model": "stub-ok:code", "fallback": []},
}


def _returns(messages: list[ModelMessage]) -> list[ToolReturnPart]:
    out: list[ToolReturnPart] = []
    for message in messages:
        if isinstance(message, ModelRequest):
            out.extend(part for part in message.parts if isinstance(part, ToolReturnPart))
    return out


def _plan(include_gate: bool) -> list[tuple[str, dict[str, Any]]]:
    steps: list[tuple[str, dict[str, Any]]] = [
        ("list_files", {"subdir": "."}),
        (
            "write_file",
            {
                "path": "dryrun/hello.txt",
                "content": "أول ملف كتبه الوكيل في وضع التجربة.\n",
            },
        ),
        (
            "remember",
            {
                "text": "وضع التجربة شغال: الملفات والذاكرة والمجدول بيردوا.",
                "tag": "dryrun",
            },
        ),
        ("recall", {"query": "dryrun"}),
        (
            "schedule_job",
            {
                "name": "dryrun-heartbeat",
                "prompt": "اكتب سطر واحد يقول إن الجوب شغال.",
                "every_minutes": 10,
            },
        ),
        # --- جوجل (بنسخة وهمية) ---
        ("gmail_search", {"query": "from:university", "limit": 3}),
        ("gmail_read", {"message_id": "msg-1"}),
        ("calendar_list", {"limit": 3}),
        ("drive_list", {"limit": 3}),
        # --- كتابة: المفروض تتحول لإجراء مستني موافقة ---
        (
            "gmail_send",
            {
                "to": "test@example.com",
                "subject": "تجربة",
                "body": "ده إيميل تجربة من وضع التجربة، مش بيتبعت لحد.",
            },
        ),
        # --- صور (بنسخة وهمية) ---
        ("generate_image", {"prompt": "لوجو بسيط لكلمة Kik", "filename": "dryrun-demo.png"}),
        # --- حواس محلية: كاميرا ورؤية (بنسخة وهمية)، تعديل وفيديو (بحقيقي) ---
        ("take_photo", {}),
        ("look_through_camera", {"question": "ايه اللي قدامي؟"}),
        (
            "ask_about_image",
            {"path": "images/dryrun-demo.png", "question": "ايه اللي في الصورة دي؟"},
        ),
        (
            "edit_image",
            {
                "path": "images/dryrun-demo.png",
                "op": "resize",
                "width": 64,
                "out_name": "dryrun-small.png",
            },
        ),
        (
            "make_video",
            {
                "slides": [
                    {"text": "كيك — تجربة فيديو", "seconds": 1},
                    {"image": "images/dryrun-demo.png", "seconds": 1},
                ],
                "out_name": "dryrun.mp4",
            },
        ),
        ("make_video_from_prompt", {"prompt": "فيديو قصير عن الشبكات"}),
        # --- البحث والكشّاف (نسخة وهمية) ---
        ("scout_github", {}),
        ("research_sources", {"topic": "قراءة PDF في بايثون"}),
        (
            "check_my_output",
            {
                "text": (
                    "الملف اتحفظ في data/workspace/report.md وحجمه 12 كيلوبايت، "
                    "وفيه 3 جداول. جربته على 4 عينات وطلع صح."
                )
            },
        ),
        # --- معايير الإنجاز: مهارة اتحملت واتفحصت قبل أي تسليم ---
        ("load_skill", {"name": "post-format"}),
        (
            "check_completion",
            {
                "skill": "post-format",
                "evidence": (
                    "1: أول سطر سؤال، من غير مقدمة\n"
                    "2: فقرة لكل فكرة وسطر فاضي\n"
                    "3: مثال واحد من الخبر\n"
                    "4: آخر سطر سؤال واحد\n"
                    "5: 92 كلمة و4 هاشتاجات"
                ),
            },
        ),
        # --- شراء: مقفول افتراضيًا ---
        (
            "request_purchase",
            {
                "item": "كتاب شبكات",
                "url": "https://example.com/book",
                "amount": 250,
                "currency": "EGP",
            },
        ),
        # --- كيك عن نفسه: ملفه ووعوده ومراجعته ---
        (
            "self_note",
            {
                "section": "lessons",
                "text": "التجربة الكاملة بتثبت إن الأدوات شغالة قبل أي مفتاح.",
            },
        ),
        (
            "promise",
            {
                "text": "أكتب مراجعة الأسبوع وأراجع أرقامي",
                "due": "+2h",
                "why": "أول تجربة لسجل الوعود",
            },
        ),
        ("promises_list", {"status": "open"}),
        ("recent_user_messages", {"limit": 5}),
        (
            "learn_style",
            {
                "note": "صاحبي بيكتب طلباته في كلمتين وبيقصد إنه فاهم، "
                "فالأحسن أنفذ على طول وأسأل سؤال واحد بس لو ناقص.",
            },
        ),
        ("my_stats", {}),
        (
            "save_weekly_review",
            {
                "what_worked": "الأدوات والمجدول والراوتر اشتغلوا في التجربة.",
                "what_didnt": "مفيش حاجة اتأكدت على ويندوز لسه.",
                "one_change": "أختبر كل أداة جديدة على ويندوز قبل ما أعتبرها خلصت.",
            },
        ),
    ]
    if include_gate:
        steps.append(
            (
                "propose_self_edit",
                {
                    "reason": "تجربة: سطر زيادة في البرومبت بيتحط ورا بوابة الاختبارات.",
                    "files": {
                        "prompts/system.md": "",  # بيتملى من الدالة اللي تحت
                    },
                },
            )
        )
        steps.append(("run_self_edit_gate", {"proposal_id": "__from_previous__"}))
    return steps


def scripted_model(include_gate: bool = False) -> FunctionModel:
    """موديل بيتبع سيناريو ثابت. نفس اللي بيحصل مع موديل حقيقي، بس من غير فلوس."""

    def script(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        available = {tool.name for tool in info.function_tools}
        returns = _returns(messages)
        step_index = len(returns)
        steps = _plan(include_gate)

        if step_index >= len(steps):
            summary = [
                "خلصت التجربة. اللي اشتغل:",
                "- الملفات: كتبت ملف في مساحة الشغل.",
                "- الذاكرة: حفظت ملاحظة واسترجتعها.",
                "- المجدول: سجلت جوب متكرر.",
                "- جوجل: قرأت من الجيميل والكالندر والدرايف (بنسخة وهمية).",
                "- الإيميل: اتسجل كإجراء مستني موافقتك، ومفيش حاجة اتبعتت.",
                "- الصور: اتعملت صورة وحفظت في مساحة الشغل.",
                "- الشراء: مقفول، ومفيش أي دفع.",
                "- ملفي عن نفسي: كتبت درس، وسجلت وعد، وكتبت مراجعة أسبوع.",
            ]
            if include_gate:
                summary.append("- تطوير الذات: اقتراح تعديل عدّى البوابة (مستني موافقتك).")
            summary.append("\nكل ده من غير أي مفتاح API ومن غير نت.")
            return ModelResponse(parts=[TextPart("\n".join(summary))])

        name, args = steps[step_index]
        if name not in available:
            return ModelResponse(
                parts=[TextPart(f"الأداة {name} مش موجودة. المتاح: {sorted(available)}")]
            )

        args = dict(args)
        if name == "propose_self_edit":
            from pathlib import Path

            prompt_path = Path(__file__).resolve().parents[2] / "prompts" / "system.md"
            base = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""
            args["files"] = {
                "prompts/system.md": base.rstrip()
                + "\n- لو لقيت معلومة قديمة في الذاكرة، قول إنها قديمة وحدّثها.\n"
            }
        if args.get("proposal_id") == "__from_previous__":
            found = EDIT_ID.search(returns[-1].content if returns else "")
            if not found:
                return ModelResponse(parts=[TextPart("مفيش رقم اقتراح في الرد اللي قبله.")])
            args["proposal_id"] = found.group(0)

        return ModelResponse(
            parts=[ToolCallPart(name, args, tool_call_id=f"call-{step_index}")]
        )

    return FunctionModel(script, model_name="stub")


def _trace(messages: list[ModelMessage]) -> list[str]:
    lines: list[str] = []
    for message in messages:
        for part in message.parts:
            if isinstance(part, ToolCallPart):
                lines.append(f"  -> أداة: {part.tool_name}")
            elif isinstance(part, ToolReturnPart):
                content = str(part.content).replace("\n", " ")[:110]
                lines.append(f"  <- نتيجة: {content}")
            elif isinstance(part, TextPart) and part.content.strip():
                lines.append(f"  == نص: {part.content.strip()[:200]}")
    return lines


def _demo_deps(settings):
    from .agent_factory import build_deps
    from .stubs import StubCamera, StubGoogle, StubImages, StubScout, StubVision

    camera = StubCamera()
    camera.out_dir = settings.workspace_dir / "camera"
    return build_deps(
        settings,
        google=StubGoogle(),
        images=StubImages(),
        camera=camera,
        vision=StubVision(),
        scout=StubScout(),
    )


def script_router(settings, include_gate: bool) -> Router:
    """راوتر كل مساراته بتروح للسيناريو المكتوب."""
    routes = {name: {"model": "stub", "fallback": []} for name in ROUTE_NAMES}
    return Router(
        settings,
        routes=routes,
        builder=lambda name: scripted_model(include_gate),
        available=lambda name: True,
        enabled=True,
    )


def fallback_router(settings) -> Router:
    """راوتر بيوري تبديل الموديل: الأول بيفشل والتاني بيرد."""
    return Router(
        settings,
        routes=DRY_ROUTES,
        builder=make_stub_model,
        available=lambda name: True,
        enabled=True,
    )


def _demo_chase(deps) -> int:
    """بيخلي أول وعد مستحق ويلاحقه، عشان نشوف الملاحقة شغالة."""
    if deps.promises is None:
        return 0
    rows = deps.db.list_promises(status="open")
    if not rows:
        return 0
    deps.db.update_promise(rows[0]["id"], due_at="2020-01-01T00:00:00+00:00")
    return len(deps.promises.chase(deps.self_model))


def _fallback_turn(agent, deps, settings):
    return run_turn(
        agent,
        deps,
        fallback_router(settings),
        "dryrun",
        "اكتبلي تقرير قصير عن الشبكات",
    )


def run_demo(settings, include_gate: bool = True) -> int:
    """تجربة كاملة قدام عينك: كل أداة وكل خطوة بتتطبع."""
    from .agent_factory import build_agent

    from .language import reply_language_label
    from .reply_mode import reply_mode_label

    print("== وضع التجربة (موديل وهمي، من غير مفاتيح ولا نت) ==")
    print(f"لغة الرد: {reply_language_label(settings)} | طريقة الرد: {reply_mode_label(settings)}")
    deps = _demo_deps(settings)
    deps.memory.init()
    if deps.scheduler:
        deps.scheduler.start()

    try:
        agent = build_agent(settings, model=scripted_model(include_gate))
        main_turn = run_turn(agent, deps, script_router(settings, include_gate), "dryrun", "جرب نفسك")
        print("\n".join(_trace(main_turn.messages)))
        print("\n-- النتيجة --")
        print(main_turn.output)
        # لازم يتقري قبل دور الراوتر، لأنه بيفضي أثر الدور
        completions = len(deps.trace.completions)

        print("\n-- تبديل الموديل (الراوتر) --")
        fallback = _fallback_turn(agent, deps, settings)
        print(f"المسار: {fallback.route} ({fallback.reason})")
        for attempt in fallback.attempts:
            state = "تمام" if attempt.ok else f"فشل: {attempt.error[:70]}"
            print(f"  - {attempt.model}: {state} ({attempt.ms}ms)")
        print(f"الرد النهائي من: {fallback.model}")
        print(fallback.output)

        ok = True
        stats = deps.memory.stats()
        print(f"\nملفات الذاكرة: {stats['notes']}")
        ok &= stats["notes"] > 0

        jobs = deps.scheduler.list() if deps.scheduler else []
        print(f"جوبات متسجلة: {len(jobs)}")
        ok &= len(jobs) > 0

        if jobs and deps.scheduler:
            deps.scheduler.tick_now(jobs[0]["id"])
            pending_inbox = deps.db.pending_inbox()
            print(f"صندوق الوارد بعد ضربة جوب: {len(pending_inbox)} رسالة")
            ok &= len(pending_inbox) > 0

        waiting = deps.db.list_pending()
        print(f"إجراءات مستنية موافقة: {len(waiting)}")
        for row in waiting:
            print(f"  - {row['id']} | {row['summary']}")
        ok &= len(waiting) >= 1

        images = list(settings.images_dir.glob("*.png")) if settings.images_dir.exists() else []
        print(f"صور متولدة: {len(images)}")
        ok &= len(images) >= 1

        google_calls = getattr(deps.google, "calls", [])
        sent = getattr(deps.google, "sent", lambda: [])()
        print(f"نداءات جوجل (وهمية): {len(google_calls)}، منها إرسال: {len(sent)}")
        ok &= len(google_calls) >= 4

        self_stats = deps.self_model.stats() if deps.self_model else {}
        print(
            f"ملف كيك عن نفسه: {self_stats.get('entries', 0)} سطر، "
            f"مراجعات: {self_stats.get('reviews', 0)}"
        )
        ok &= self_stats.get("entries", 0) >= 1
        ok &= self_stats.get("reviews", 0) >= 1

        promise_stats = deps.promises.stats() if deps.promises else {}
        print(
            f"وعود: مفتوحة {promise_stats.get('open', 0)} | "
            f"اتنفذت {promise_stats.get('done', 0)} | اتلغت {promise_stats.get('dropped', 0)}"
        )
        ok &= promise_stats.get("open", 0) >= 1

        voice_stats = deps.owner_voice.stats() if deps.owner_voice else {}
        print(
            f"صوت صاحبي: نسخة {voice_stats.get('version')} | "
            f"ملاحظات {voice_stats.get('notes', 0)}"
        )
        ok &= voice_stats.get("notes", 0) >= 1
        ok &= bool(voice_stats.get("baseline_chars", 0))

        camera = deps.camera
        captures = getattr(camera, "captures", 0)
        questions = getattr(deps.vision, "questions", [])
        print(f"صور كاميرا: {captures} | أسئلة رؤية: {len(questions)}")
        ok &= captures >= 1 and len(questions) >= 1

        edited = sorted((settings.workspace_dir / "images").glob("dryrun-small.png"))
        print(f"صورة معدّلة: {len(edited)}")
        ok &= bool(edited)

        videos = sorted((settings.workspace_dir / "videos").glob("*.mp4"))
        print(f"فيديوات: {len(videos)}" + (f" ({videos[0].stat().st_size // 1024} كيلوبايت)" if videos else ""))
        if videos:
            ok &= videos[0].stat().st_size > 1000
        else:
            print("  (مفيش ffmpeg على الجهاز: الفيديو بيقول كده بدل ما يقع)")

        scout_runs = getattr(deps.scout, "runs", 0)
        print(f"كشّاف المصادر: {scout_runs} دورة (وهمية، من غير نت)")
        ok &= scout_runs >= 1

        import tempfile
        from pathlib import Path as _Path

        from .quality import QualityGuard

        guard = QualityGuard(_Path(tempfile.mkdtemp(prefix="kik-quality-")) / "outputs.jsonl")
        sample = (
            "في هذا المقال سوف نتحدث عن الأتمتة. الأتمتة مهمة جدا في عالم اليوم. "
            "الأتمتة تساعد الشركات على النمو. الأتمتة توفر الوقت والجهد. "
            "الأتمتة تقلل الأخطاء. الأتمتة تحسن الجودة. "
            "الأتمتة تفتح مجالات جديدة. الأتمتة تطور الخدمات. "
            "الأتمتة تسرّع العمل. في الختام، الأتمتة مفيدة للجميع."
        )
        flagged = guard.check(sample)
        passed = guard.check(main_turn.output)
        print(f"فحص الشكل: النص القالبي أخد {len(flagged)} ملاحظة، ورد كيك أخد {len(passed)}")
        ok &= len(flagged) >= 2 and not passed

        log_rows = deps.trace.completions
        print(f"معايير الإنجاز: {completions} فحص مسجل")
        for check in log_rows.values():
            state = "تمام" if check.ok else f"{len(check.failed)} مش متحقق"
            print(f"  - {check.skill}: {len(check.entries)} معيار ({state})")
        ok &= completions >= 1

        chased = _demo_chase(deps)
        print(f"وعود اتلاحقت: {chased}")
        ok &= chased >= 1

        ideas = [row for row in deps.db.list_proposals(limit=10) if row["status"] == "idea"]
        print(f"أفكار من المراجعة: {len(ideas)}")
        ok &= len(ideas) >= 1

        turns = deps.db.recent_turns()
        print(f"ردود متسجلة في سجل الموديلات: {len(turns)}")
        print(format_turns(turns[:4]))
        ok &= len(turns) >= 2
        ok &= fallback.route == "writing"
        ok &= fallback.fallback_used and any(not a.ok for a in fallback.attempts)

        print("\nالحالة:", "تمام" if ok else "فيه حاجة مش مظبوطة")
        return 0 if ok else 1
    finally:
        if deps.scheduler:
            deps.scheduler.shutdown()


def smoke(settings) -> tuple[bool, str]:
    """نسخة سريعة وصامتة، دي اللي بوابة التعديل بتشغلها."""
    from .agent_factory import build_agent

    deps = _demo_deps(settings)
    deps.memory.init()
    if deps.scheduler:
        deps.scheduler.start()
    try:
        agent = build_agent(settings, model=scripted_model(False))
        main_turn = run_turn(agent, deps, script_router(settings, False), "smoke", "smoke")
        if not str(main_turn.output).strip():
            return False, "الوكيل رجع رد فاضي."
        if not deps.trace.completions:
            return False, "فحص معايير الإنجاز ماتسجلش."
        if not all(check.ok for check in deps.trace.completions.values()):
            return False, "فحص معايير الإنجاز رجع معيار مش متحقق."
        if deps.memory.stats()["notes"] < 1:
            return False, "الذاكرة ماتكتبتش."
        jobs = deps.scheduler.list() if deps.scheduler else []
        if not jobs:
            return False, "الجوب ماتسجلش في المجدول."
        if deps.scheduler:
            deps.scheduler.tick_now(jobs[0]["id"])
        if not deps.db.pending_inbox():
            return False, "صندوق الوارد مافيهوش حاجة بعد ضربة الجوب."
        if not deps.db.list_pending():
            return False, "الإجراءات اللي محتاجة موافقة ماتسجلتش."
        if getattr(deps.google, "sent", lambda: [])():
            return False, "حصل إرسال إيميل في وضع التجربة، ده مش مفروض."
        if not list(settings.images_dir.glob("*.png")):
            return False, "الصورة ماتولدتش."

        fallback = _fallback_turn(agent, deps, settings)
        if not fallback.output.strip():
            return False, "الراوتر رجع رد فاضي."
        if not fallback.fallback_used:
            return False, "الراوتر ماجربش البديل."
        if fallback.model != "stub-ok:writing":
            return False, f"الراوتر اختار موديل غلط: {fallback.model}"
        if not deps.db.recent_turns():
            return False, "سجل الموديلات مافيهوش ردود."
        if deps.self_model is None or deps.self_model.stats().get("entries", 0) < 1:
            return False, "ملف كيك عن نفسه ماتكتبش."
        if deps.self_model.stats().get("reviews", 0) < 1:
            return False, "المراجعة الأسبوعية ماتكتبتش."
        if deps.promises is None or deps.promises.stats().get("open", 0) < 1:
            return False, "الوعد ماتسجلش."
        if _demo_chase(deps) < 1:
            return False, "ملاحقة الوعود ماشتغلتش."
        if not [row for row in deps.db.list_proposals(limit=10) if row["status"] == "idea"]:
            return False, "فكرة المراجعة ماتسجلتش."
        if deps.owner_voice is None or deps.owner_voice.stats().get("notes", 0) < 1:
            return False, "ملاحظة الأسلوب ماتسجلتش."
        if getattr(deps.camera, "captures", 0) < 1:
            return False, "الكاميرا ماتجربتش."
        if not getattr(deps.vision, "questions", []):
            return False, "الرؤية ماتجربتش."
        if not list((settings.workspace_dir / "images").glob("dryrun-small.png")):
            return False, "تعديل الصورة ماشتغلش."
        return True, "تمام"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    finally:
        if deps.scheduler:
            deps.scheduler.shutdown()

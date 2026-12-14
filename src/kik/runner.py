"""دور واحد في المحادثة: يختار المسار، يجرب الموديلات بالترتيب، ويسجل مين رد.

التاريخ بيتنقل زي ما هو بين الموديلات، فلو كلود وقع وكمّل جيميني،
جيميني بيلاقي كل اللي اتقال قبله.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any

from .model_choice import OfflineError, choose, label_for
from .router import RouterError, split_route

log = logging.getLogger("kik.runner")


@dataclass
class Attempt:
    model: str
    ok: bool
    error: str = ""
    ms: int = 0


@dataclass
class TurnResult:
    output: str
    route: str
    reason: str
    model: str
    attempts: list[Attempt] = field(default_factory=list)
    usage: str = ""
    label: str = ""
    model_note: str = ""
    messages: list = field(default_factory=list)
    quality: str = ""
    # أثر الدور: مهارات اتحملت وفحوص معايير إنجاز (بيتقرا في finish_answer)
    trace: Any = None

    @property
    def fallback_used(self) -> bool:
        return len(self.attempts) > 1

    def summary(self) -> str:
        text = f"المسار: {self.route} | الموديل: {self.model}"
        if self.fallback_used:
            tried = "، ".join(a.model for a in self.attempts)
            text += f" | جرّب: {tried}"
        return text


QUALITY_MIN_CHARS = 300


def quality_pass(agent, deps, output: str, result: Any, model, question: str = "") -> tuple[str, str]:
    """فحص الشكل بعد الرد. لو فيه مشاكل، محاولة إعادة كتابة واحدة بس.

    بيرجع (النص النهائي، ملاحظة عن اللي حصل).
    """
    settings = deps.settings
    if not getattr(settings, "quality_gate", True):
        return output, ""
    if len((output or "").strip()) < QUALITY_MIN_CHARS:
        return output, ""

    from .quality import QualityGuard, quality_path, rewrite_prompt

    guard = QualityGuard(quality_path(settings))
    issues = guard.check(output, question)
    if not issues:
        guard.remember(output)
        return output, ""

    try:
        revised = agent.run_sync(
            rewrite_prompt(output, issues),
            deps=deps,
            message_history=list(result.all_messages()),
            model=model,
        )
        candidate = str(revised.output).strip()
    except Exception as exc:  # noqa: BLE001 - الفحص مش يستاهل يوقّع الرد
        log.warning("إعادة الكتابة فشلت: %s: %s", type(exc).__name__, exc)
        return output, f"فحص الشكل: {len(issues)} ملاحظة (ومحاولة التعديل فشلت)"

    after = guard.check(candidate) if candidate else ["رد فاضي"]
    chosen = candidate if candidate and len(after) < len(issues) else output
    guard.remember(chosen)
    log.info("[quality] %d -> %d ملاحظة", len(issues), len(after))
    return chosen, f"عدّلت الشكل: {len(issues)} ملاحظة قبل، {len(after)} بعد"


def _usage_text(result: Any) -> str:
    try:
        usage = result.usage
        return f"in={getattr(usage, 'input_tokens', 0)} out={getattr(usage, 'output_tokens', 0)}"
    except Exception:  # noqa: BLE001
        return ""


def run_turn(
    agent,
    deps,
    router,
    chat_id: str,
    text: str,
    history: list | None = None,
    force_route: str | None = None,
):
    """بينفّذ دور واحد. بيرجع TurnResult، أو بيرمي RouterError لو كل المحاولات وقعت."""
    forced, body = split_route(text)
    forced = force_route or forced
    # كل دور بيبدأ بأثر فاضي: مهارات النهارده مش مهارات الدور اللي فات
    trace = getattr(deps, "trace", None)
    if trace is not None:
        trace.reset()
    settings = getattr(deps, "settings", None)
    choice = None
    if settings is not None:
        try:
            choice = choose(settings)
        except OfflineError as exc:
            raise RouterError(str(exc)) from exc

    if settings is not None:
        try:
            from .stt_local import release_if_idle

            release_if_idle(settings)
            if choice is not None and choice.local:
                # قاعدة: مش بنسيب التفريغ والموديل المحلي في الرام في نفس الوقت
                from .stt_local import release as release_asr

                release_asr()
        except Exception:  # noqa: BLE001 - تنضيف الرام مايوقفش الدور
            pass

    plan = router.plan(body, forced_route=forced)
    if choice is not None and choice.local and plan.models[:1] != [choice.model]:
        plan.models = [choice.model] + [name for name in plan.models if name != choice.model]

    attempts: list[Attempt] = []
    for index, name in enumerate(plan.models):
        started = time.monotonic()
        try:
            model = router.build(name)
        except Exception as exc:  # noqa: BLE001
            error = f"بناء الموديل فشل: {type(exc).__name__}: {exc}"
            attempts.append(Attempt(name, False, error))
            log.warning("موديل %s ماتبناش: %s", name, error)
            continue

        try:
            result = agent.run_sync(
                body,
                deps=replace(deps, chat_id=chat_id),
                message_history=list(history or []),
                model=model,
            )
        except Exception as exc:  # noqa: BLE001 - أي خطأ بروفايدر = جرّب اللي بعده
            ms = int((time.monotonic() - started) * 1000)
            error = f"{type(exc).__name__}: {exc}"
            attempts.append(Attempt(name, False, error[:500], ms))
            deps.db.log_turn(chat_id, plan.route, name, index, False, error[:500], "")
            log.warning("موديل %s وقع بعد %dms: %s", name, ms, error[:200])
            continue

        ms = int((time.monotonic() - started) * 1000)
        usage = _usage_text(result)
        final_output, quality_note = quality_pass(
            agent, replace(deps, chat_id=chat_id), str(result.output), result, model, body
        )
        attempts.append(Attempt(name, True, "", ms))
        deps.db.log_turn(chat_id, plan.route, name, index, True, "", usage)
        log.info("[router] route=%s model=%s attempt=%d %dms", plan.route, name, index, ms)
        return TurnResult(
            output=final_output,
            quality=quality_note,
            trace=trace,
            route=plan.route,
            reason=plan.reason,
            model=name,
            label=label_for(name, settings),
            model_note=(choice.note if choice is not None else ""),
            attempts=attempts,
            usage=usage,
            messages=list(result.all_messages()),
        )

    detail = "؛ ".join(f"{a.model}: {a.error[:120]}" for a in attempts) or "مفيش موديل متاح"
    deps.db.log_turn(chat_id, plan.route, "", len(attempts), False, detail, "")
    raise RouterError(f"كل الموديلات وقعت. {detail}")


def format_turns(rows: list[dict]) -> str:
    if not rows:
        return "مفيش ردود متسجلة لسه."
    lines = []
    for row in rows:
        mark = "OK " if row.get("ok") else "FAIL"
        detail = f" | {row['error'][:80]}" if row.get("error") else ""
        lines.append(
            f"- {row['ts'][11:19]} | {row['route']} | {row['model'] or '(مفيش)'} "
            f"| محاولة {row['attempt']} | [{mark}]{detail}"
        )
    return "\n".join(lines)


def format_stats(rows: list[dict]) -> str:
    if not rows:
        return "مفيش إحصائيات لسه."
    return "\n".join(
        f"- {row['model'] or '(مفيش)'} | {row['route']} | {row['n']} رد "
        f"| نجح {row['ok_count'] or 0} | آخر مرة {str(row['last_ts'])[:16]}"
        for row in rows
    )


def with_model_footer(text: str, result, settings=None) -> str:
    """بيحط سطر صغير تحت الرد: مين رد، محلي ولا سحابي."""
    if settings is not None and not getattr(settings, "show_model", True):
        return text
    label = getattr(result, "label", "") or label_for(getattr(result, "model", ""))
    if not label:
        return text
    note = getattr(result, "model_note", "")
    line = f"— الموديل: {label}"
    if note:
        line += f" · {note}"
    return f"{text}\n\n{line}"


def stream_turn(agent, deps, text: str, on_chunk=None):
    """بيرسل أجزاء الرد أول ما تتكتب. لو الموديل مش بيدعم، بيرجع None عشان المتصل يكمل عادي."""
    emit = on_chunk or (lambda chunk: print(chunk, end="", flush=True))
    stream = getattr(agent, "run_stream_sync", None)
    if stream is None:
        return None
    try:
        with stream(text, deps=deps) as result:
            for chunk in result.stream_text(delta=True):
                if chunk:
                    emit(chunk)
            return result
    except Exception:  # noqa: BLE001
        return None


def finish_answer(text: str, result=None, settings=None) -> str:
    """الرد النهائي: تحذير الأوامر الخطيرة، وبعده سطر مين رد."""
    from .tech_support import guard

    from .validate import format_notes, validate_output

    body = text or ""
    if result is not None:
        body = with_model_footer(body, result, settings)
    body = guard(body, settings)
    # طبقة التحقق بتمشي على كل رد، مش في آخر الشغل
    try:
        problems = validate_output(
            body, settings, result, trace=getattr(result, "trace", None)
        )
    except Exception:  # noqa: BLE001
        problems = []
    return body + format_notes(problems)

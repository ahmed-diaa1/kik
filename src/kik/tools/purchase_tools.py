"""شراء وحجوزات: مقفول افتراضيًا، ومفيش أي تنفيذ حقيقي.

النسخة دي بتسجل الطلب بس، وبتحتاج توصيل مزود دفع وموافقة صريحة لكل عملية
قبل ما تبقى قادرة تدفع أي حاجة.
"""
from __future__ import annotations

from pydantic_ai import RunContext

from ..approvals import request_action
from ..deps import AgentDeps


def register_purchase_tools(agent) -> None:
    @agent.tool
    def request_purchase(
        ctx: RunContext[AgentDeps],
        item: str,
        url: str,
        amount: float,
        currency: str = "EGP",
        reason: str = "",
    ) -> str:
        """يطلب شراء حاجة. مقفول افتراضيًا: مابيدفعش ومابيحجزش أي حاجة."""
        if not ctx.deps.settings.enable_purchases:
            return (
                "الشراء مقفول في النسخة دي (ENABLE_PURCHASES=false)، ومفيش أي دفع اتعمل. "
                "لو عايز توصّله بعدين، ده محتاج مزود دفع وموافقة لكل عملية."
            )
        if not (item or "").strip():
            return "اكتب اسم الحاجة اللي عايز تشتريها."
        summary = f"شراء {item} بـ {amount} {currency}"
        pending_id = request_action(
            ctx.deps.db,
            "purchase",
            ctx.deps.chat_id,
            summary,
            {
                "item": item,
                "url": url,
                "amount": amount,
                "currency": currency,
                "reason": reason,
            },
        )
        return (
            f"سجلت طلب الشراء {pending_id}: {summary}\n"
            "بس التنفيذ لسه مش موصول: مفيش مزود دفع، ومفيش أي حاجة اتدفعت. "
            "حتى لو وافقت، هيفضل واقف عند نفس النقطة."
        )

"""تطوير الذات: اقتراح تعديل -> بوابة اختبارات -> موافقة بشر -> تطبيق."""
from .gate import approve, create_proposal, run_gate
from .protected import check_editable, scan_new_tokens
from .propose import Proposal, propose_from_goal

__all__ = ["approve", "create_proposal", "run_gate", "check_editable", "scan_new_tokens", "propose_from_goal", "Proposal"]

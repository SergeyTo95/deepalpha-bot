"""Single account-authority catalogue for the approved tariff design.

Describes the target feature matrix separately from active billing.
No plan or client-supplied flag can activate a charge.
"""
from services.velia_creem_billing import PLANS, RANK
from services.velia_credit_meter import DAILY_UNITS, credits

FEATURES = {
    "chat": ("standard",)*4,
    "voice": ("standard",)*4,
    "vision_documents": ("standard",)*4,
    "agent": ("basic","full","advanced","advanced"),
    "medical_nutrition_finance": ("standard",)*4,
    "travel": ("standard",)*4,
    "integrations": ("basic","full","full","full"),
    "research_it": ("basic","full","deep","deep"),
    "deepalpha": ("basic","full","advanced","advanced"),
    "subchats_mini_agents": ("standard",)*4,
    "scheduled_tasks": ("unavailable","standard","advanced","priority"),
    "quantum_pro": ("unavailable","credits","credits","credits"),
}

def design(plan):
    code = plan if isinstance(plan,str) and plan in RANK else "free"
    rank=RANK[code]
    return {
        "version":"2026-12-24.1",
        "status":"preview",
        "enforced":False,
        "plan_code":code,
        "features":{key: levels[rank] for key,levels in FEATURES.items()},
        "daily_free_credits":credits(DAILY_UNITS) if rank==0 else None,
        "monthly_paid_credits":PLANS[code]["credits"] if rank else None,
        "paid_balance_rolls_over":True,
        "daily_free_rolls_over":False,
        "company_wallet_separate":True,
        "billing_activation_pending":True,
    }

def catalog():
    return [design(code) for code in ("free","plus","pro","max")]

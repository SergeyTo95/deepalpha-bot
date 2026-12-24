from services import velia_treasurer as treasury, velia_plan_policy as policy


def test_plan_design_keeps_paid_rollover_and_free_is_separate():
    all_plans=policy.catalog()
    assert [x["plan_code"] for x in all_plans]==["free","plus","pro","max"]
    assert [x["monthly_paid_credits"] for x in all_plans]==[None,1200,3000,6500]
    assert all_plans[0]["daily_free_credits"]=="5.00"
    assert all(p["paid_balance_rolls_over"] and not p["daily_free_rolls_over"] and not p["enforced"] for p in all_plans)
    assert all(p["features"]["chat"]=="standard" for p in all_plans)
    assert all_plans[0]["features"]["quantum_pro"]=="unavailable"
    assert all_plans[1]["features"]["quantum_pro"]=="credits"
    assert policy.design("owner")["plan_code"]=="free"


def test_treasurer_missing_sources_and_anomalies_without_customer_data():
    data={"usage":[("flash","shadow",5,4,0.001,50,50,0,1,0)],
          "invoices":[("plus","subscription",1,1499,0,1)],
          "crypto":None,"wallet":[(100,1000,1)],"refund_gap":[(5,0)]}
    codes={code for code,_ in treasury.alerts(data)}
    assert codes=={"coverage","unpriced","invoice_conflict","negative_balance","refund_gap"}


def test_owner_treasury_page_is_read_only_and_marks_unknown(monkeypatch):
    from services import velia_owner_console as owner
    monkeypatch.setattr(treasury,"refresh",lambda:{"checked_at":"2026-12-24T00:00:00Z",
        "sources":{"usage":[("flash","shadow",1,0,None,0,0,0,1,0)],"wallet":None},
        "alerts":[("coverage","Пример <script>")]})
    html=owner.treasury()
    assert "Нет данных" in html and "Источник недоступен" in html
    assert "<script>" not in html and "Пример &lt;script&gt;" in html
    assert "<form" not in html and "Теневой учёт" in html

"""Deterministic, read-only financial calculators. No model-generated arithmetic."""
from decimal import Decimal, localcontext
from desktop.finance import amount, fields, fail, currency

D = Decimal
TOOLS = {
    "business": ("Бизнес: прогноз денежных средств", [
        ("opening", "Начальный остаток", "50000"), ("revenue", "Месячные поступления", "20000"),
        ("expenses", "Месячные расходы", "12000"), ("growth", "Рост поступлений в месяц, %", "5"),
        ("months", "Месяцев", "12")]),
    "break_even": ("Точка безубыточности", [
        ("fixed", "Постоянные затраты", "10000"), ("price", "Цена единицы", "100"),
        ("variable", "Переменные затраты на единицу", "60")]),
    "saas": ("SaaS: юнит-экономика", [
        ("customers", "Платящих клиентов", "500"), ("arpu", "Выручка на клиента в месяц", "20"),
        ("margin", "Валовая маржа, %", "80"), ("churn", "Месячный отток, %", "3"),
        ("cac", "Стоимость привлечения клиента", "100")]),
    "loan": ("Кредит: аннуитет", [
        ("principal", "Сумма кредита", "100000"), ("annual_rate", "Номинальная годовая ставка, %", "8"),
        ("months", "Срок в месяцах", "120")]),
    "compound": ("Накопления и сложный процент", [
        ("principal", "Начальный капитал", "10000"), ("contribution", "Пополнение в конце месяца", "500"),
        ("annual_rate", "Номинальная годовая ставка, %", "5"), ("months", "Месяцев", "120")]),
    "dcf": ("DCF: сценарная оценка предприятия", [
        ("fcff", "FCFF за базовый год", "100000"), ("growth", "Годовой рост FCFF, %", "5"),
        ("discount", "WACC, %", "12"), ("terminal_growth", "Терминальный рост, %", "2"),
        ("years", "Лет явного прогноза", "5"), ("cash", "Избыточные денежные средства", "10000"),
        ("debt", "Долг", "20000")]),
    "net_worth": ("Чистый капитал", [
        ("assets", "Активы без двойного учёта", "100000"), ("liabilities", "Обязательства", "25000")]),
    "income": ("Работа: экономика заказа", [
        ("revenue", "Выручка по заказу", "1000"), ("expenses", "Прямые расходы", "100"),
        ("hours", "Затраченные часы", "20")]),
    "pnl": ("P&L: введённые начисленные суммы", [
        ("revenue", "Признанная выручка", "100000"), ("cogs", "Себестоимость продаж", "40000"),
        ("opex", "Операционные расходы без амортизации", "20000"), ("da", "Амортизация", "5000"),
        ("interest", "Процентные расходы", "2000"), ("tax", "Налог на прибыль (сумма)", "6000")]),
    "stress": ("Стресс-тест портфеля", [
        ("value", "Текущая стоимость", "100000"), ("shock", "Изменение стоимости, %", "-30")]),
}
ROLES = {
    "cfo": ("Финансовый директор", "Проверь P&L, денежный поток, кассовые разрывы и допущения."),
    "accountant": ("Бухгалтер", "Раздели начисления и денежные операции; проверь документы и сверку."),
    "investor": ("Инвестиционный аналитик", "Сравни активы по источникам, оценке, риску и альтернативным сценариям."),
    "economist": ("Экономист", "Исследуй макроэкономические показатели, даты и первичные источники."),
    "quant": ("Количественный аналитик", "Проверь методику доходности, историю, волатильность и просадки."),
    "risk": ("Риск-аналитик", "Проверь концентрацию, ликвидность, стресс-сценарии и ограничения данных."),
    "auditor": ("Аудитор расчётов", "Независимо проверь арифметику, валюты, единицы, полноту и источники."),
    "planner": ("Финансовый планировщик", "Составь сценарии бюджета, резерва и достижения цели."),
    "tax": ("Налоговый помощник", "Уточни юрисдикцию и период; используй официальные нормы, не обещай точный налог без исходных данных."),
}


def signed(value):
    if isinstance(value, str) and value.startswith("-"):
        return -amount(value[1:])
    return amount(value)


def output(value):
    # Full fixed-point result, no floating-point coercion.
    if not value.is_finite() or abs(value) > D("1e100"):
        fail("finance_result_out_of_range")
    return format(value, "f") if value else "0"


def pct(value, low=D("-99"), high=D("1000")):
    n = signed(value)
    if not low <= n <= high:
        fail("finance_invalid_rate")
    return n / 100


def integer(value, limit):
    n = amount(value)
    if n != n.to_integral_value() or not 1 <= n <= limit:
        fail("finance_invalid_period")
    return int(n)


def catalog():
    return {"tools": [{"id": key, "title": title,
                       "fields": [{"key": k, "label": label, "default": default} for k, label, default in spec]}
                      for key, (title, spec) in TOOLS.items()],
            "roles": [{"id": key, "name": name, "task_template": template} for key, (name, template) in ROLES.items()]}


def calculate(tool, raw, code):
    currency(code)
    if not isinstance(tool, str) or tool not in TOOLS:
        fail("finance_unknown_calculator")
    fields(raw, tuple(f[0] for f in TOOLS[tool][1]))
    with localcontext() as ctx:
        ctx.prec = 70
        a = lambda k: amount(raw[k])
        result, series, notes = {}, [], []
        if tool == "business":
            balance = signed(raw["opening"])
            revenue, expenses = a("revenue"), a("expenses")
            growth, months = pct(raw["growth"]), integer(raw["months"], 120)
            first_gap = 0 if balance < 0 else None
            for i in range(1, months + 1):
                balance += revenue - expenses
                if balance < 0 and first_gap is None:
                    first_gap = i
                series.append({"period": i, "balance": output(balance)})
                revenue *= 1 + growth
            result = {"first_month_cash_flow": a("revenue")-expenses, "closing_cash": balance}
            notes = ["Постоянные расходы, поступления изменяются по заданному сценарию. Без налогов, инвестиций и финансирования."]
        elif tool == "break_even":
            contribution = a("price") - a("variable")
            result = {"contribution_per_unit": contribution, "break_even_units": a("fixed")/contribution if contribution > 0 else None}
            notes = ["При неположительном вкладе на единицу обычная точка безубыточности недостижима."]
        elif tool == "saas":
            customers, arpu = a("customers"), a("arpu")
            if customers != customers.to_integral_value():
                fail("finance_invalid_amount")
            margin, churn, cac = pct(raw["margin"], D(0), D(100)), pct(raw["churn"], D(0), D(100)), a("cac")
            gross = arpu*margin
            ltv = gross/churn if churn else None
            result = {"mrr": customers*arpu, "arr_run_rate": customers*arpu*12,
                      "gross_profit_per_customer_month": gross, "simple_ltv": ltv,
                      "ltv_cac": ltv/cac if ltv is not None and cac else None,
                      "cac_payback_months": cac/gross if gross else None}
            notes = ["LTV = ARPU × валовая маржа / месячный отток. Упрощённая модель постоянного churn; ARR — темп, не прогноз."]
        elif tool in ("loan", "compound"):
            principal = a("principal")
            rate = pct(raw["annual_rate"], D(0), D(100))/12
            n = integer(raw["months"], 600)
            factor = (1+rate)**n
            if tool == "loan":
                payment = principal*rate*factor/(factor-1) if rate else principal/n
                result = {"monthly_payment": payment, "total_paid": payment*n, "total_interest": payment*n-principal}
                notes = ["Фиксированная номинальная ставка, ежемесячные платежи, без комиссий и страховок."]
            else:
                contribution = a("contribution")
                ending = principal*factor + contribution*((factor-1)/rate if rate else n)
                invested = principal+contribution*n
                result = {"ending_value": ending, "total_contributed": invested, "scenario_gain": ending-invested}
                notes = ["Постоянная ставка, пополнения в конце месяца, без налогов и комиссий. Не гарантированная доходность."]
        elif tool == "dcf":
            fcff, growth = signed(raw["fcff"]), pct(raw["growth"])
            wacc, terminal = pct(raw["discount"], D("0.01"), D(100)), pct(raw["terminal_growth"], D("-99"), D(100))
            n = integer(raw["years"], 30)
            if wacc <= terminal:
                fail("finance_invalid_terminal_growth")
            pv = D(0)
            for year in range(1, n+1):
                fcff *= 1+growth
                pv += fcff/(1+wacc)**year
                series.append({"period": year, "fcff": output(fcff)})
            tv = fcff*(1+terminal)/(wacc-terminal)/(1+wacc)**n
            result = {"explicit_cash_flow_pv": pv, "terminal_value_pv": tv,
                      "enterprise_value": pv+tv, "equity_value": pv+tv+a("cash")-a("debt")}
            notes = ["FCFF дисконтируется WACC; терминальная стоимость по Гордону. Сценарий, не рыночная цена."]
        elif tool == "net_worth":
            result = {"net_worth": a("assets")-a("liabilities")}
            notes = ["Суммы должны быть приведены к одной валюте и одной дате; исключить двойной учёт."]
        elif tool == "income":
            net = a("revenue")-a("expenses")
            hours = a("hours")
            result = {"contribution": net, "contribution_per_hour": net/hours if hours else None}
            notes = ["До налогов и непредоставленных косвенных расходов."]
        elif tool == "pnl":
            revenue, cogs = a("revenue"), a("cogs")
            gross = revenue-cogs
            ebitda = gross-a("opex")
            ebit = ebitda-a("da")
            result = {"gross_profit": gross, "ebitda": ebitda, "ebit": ebit,
                      "pretax_profit": ebit-a("interest"), "net_profit": ebit-a("interest")-a("tax")}
            notes = ["Расчёт только по начисленным суммам пользователя, не бухгалтерская отчётность и не налоговая декларация."]
        elif tool == "stress":
            shock = pct(raw["shock"], D(-100), D(1000))
            value = a("value")
            result = {"scenario_value": value*(1+shock), "scenario_change": value*shock}
            notes = ["Однофакторный сценарий без учёта ликвидности, корреляций и вероятности."]
        report = {"tool": tool, "currency": code, "results": {k: output(v) if v is not None else None for k,v in result.items()},
                  "series": series, "assumptions": notes, "saved": False}
        if tool == "business":
            report["first_negative_month"] = first_gap
        return report

"""Public-facing scientific content, independent of private execution metadata.
The owner keeps the full machine audit, proof files and billing in the UI.
"""
import re
from desktop.math_lab import BRAND, ORBIT_LEMMA, COLLATZ9_SOURCE, COLLATZ9_RELATED, recent_audit

# These are technical sections and provider receipts, not mathematical content.
TECH_BLOCK=re.compile(r'```(?:lean\w*|math-claim|math-invariant|math-chain|math-cycle-pair|json)[^\n]*\n.*?(?:```|\Z)',re.I|re.S)
COST_LINE=re.compile(r'(?i)(?:estimated_cost|input_tokens|output_tokens|prompt_tokens|completion_tokens|\bcost\b|\bUSD\b|(?:расход|стоимост|затрат|токен|тарификац|списан)\w*.*(?:ИИ|модел|сеанс|сесси|запрос|\d|\$)|\$\s*0[.,]\d+)')
def scientific_text(text):
    text=TECH_BLOCK.sub('',str(text))
    text=re.sub(r'(?i)\blean_verified\b','подтверждено формально',text)
    text=re.sub(r'(?i)\blean_(?:inverse|extrema|control)\b','проверенная лемма',text)
    text=re.sub(r'(?i)\blean_[a-z0-9_]+\b','формальная проверка',text)
    text=re.sub(r'(?i)\blean(?:4)?\b|\bleam\b','формальная проверка',text)
    text=re.sub(r'(?i)\bflash_(?:luna|deepinfra)\b','исследователь',text)
    return '\n'.join(line.replace('**','').replace('`','') for line in text.splitlines() if not COST_LINE.search(line)).strip()

def relation(raw):
    if not isinstance(raw,dict):return ''
    return f"{raw.get('left','')} {raw.get('op','')} {raw.get('right','')}"

def scientific_report(job):
    v=job['verification']
    titles={'verified_identity':'Точное доказательство полиномиального тождества','disproved_identity':'Точное опровержение полиномиального тождества','not_formally_verified':'Промежуточный научный отчёт: формального доказательства нет','disproved_orbit':'Точное опровержение расходимости: найдено повторение'}
    out=[f'# {BRAND}',f'## {titles[v["status"]]}',job['question']]
    if job['mode']=='identity':
        terms=v['difference']
        out+=['## Нормализация полиномиального тождества','Разность левой и правой частей представлена каноническими коэффициентами над рациональными числами.']
        if not terms:out+=['Разность тождественно равна нулю.']
        else:
            out+=['Ненулевые коэффициенты (степени x, y, z, t):']
            out += [f"{row['powers']}: {row['coefficient']}" for row in terms]
    if job['mode']=='collatz9':
        e=v['finite_computation'];out+=['## Математическая постановка и проверенные результаты',ORBIT_LEMMA,
            f"Точная орбита из 1: {e['steps_checked']} переходов. "+('Обнаружено повторение.' if e['status']=='repeat_found' else 'Повторений в проверенном диапазоне нет.'),
            'Первые члены: '+', '.join(e['prefix'])+'.',
            'Конечная орбита не доказывает расходимость.']
        if e['status']=='repeat_found':
            out+=[f"Повторение n={e['repeated_value']} при индексах {e['first_repeat_at']} и {e['repeated_at']}, период {e['period']}."]
        if v.get('lean_extrema',{}).get('status')=='lean_verified':
            out+=['Формально подтверждено: при m≥1 и 2^v·n=9m+1, если n≥m, то v≤3; если n≤m, то v≥4; n не кратно 3.']
        if v.get('lean_inverse',{}).get('status')=='lean_verified':
            out+=['Формально подтверждено: для положительного нечётного y и v≥1 предшественник m существует тогда и только тогда, когда 2^v·y≡1 (mod 9), и имеет вид m=(2^v·y−1)/9. Для y, не кратного 3, дополнительное требование 3∤m исключает 2^v·y≡1 (mod 27); остаются ровно два класса v mod 18. Это характеристика одного перехода.']
        c=v.get('cycle_search')
        if c:
            out+=['## Исключение конечных периодов',
                  f"Наименьшие периоды от 1 до {c['excluded_through']} исключены полностью." if c['excluded_through'] else 'Непрерывный диапазон периодов пока не исключён.',
                  f"Проверено {c['candidates_checked']} кандидатов и {c['transitions_checked']} переходов.",
                  'Для цикла наименьшего периода k все k элементов различны, положительны, нечётны и не делятся на 3. Поэтому 9^k < 2^W ≤ ∏(9+1/a_i), где a_i — k наименьших допустимых чисел. При минимуме m также 2^W ≤ (9+1/m)^k. Целочисленный двоичный поиск даёт границу m; допустимые минимумы проверены точно. Выход ниже m, нарушение W или ранний возврат исключают кандидата.',
                  'Проверка относится только к заявленному диапазону, не к циклам любой длины.']
            if c.get('cycles'):out+=['Найденные циклы (достижимость из 1 не установлена): '+str(c['cycles'])]
        inv=v.get('inverse_search',{})
        if inv.get('targets'):
            out+=['## Обратная динамика',f"Проверено {inv['edges_checked']} обратных переходов, глубина до {inv['depth_limit']}, показатели до {inv['exponent_limit']}.",
                  'Каждое ребро независимо сверено прямой рекурсией.']
            for row in inv['targets']:
                label='Возврат к 1' if row['target']=='return_to_one' else 'Контроль известного члена орбиты'
                out+=[f"{label}: полная глубина {row['complete_depth']}, пересечений с прямой орбитой: {len(row['matches'])}."]
            if inv.get('return_witness'):out+=['Точный путь возврата: '+str(inv['return_witness'])]
            out+=['Ограниченное отсутствие пересечений не исключает длинные пути или циклы после переходного участка.']
        if v.get('lean_chain',{}).get('status')=='lean_verified':
            out+=['## Общая лемма о конечной цепочке',
                  'Для любой конечной последовательности a_0,…,a_d и показателей v_i с 2^{v_i}·a_{i+1}=9a_i+1 справедливо 2^W·a_d=9^d·a_0+C_d, где V_i=Σ_{j<i}v_j, W=V_d, C_0=0, C_{i+1}=9C_i+2^{V_i}.',
                  'При d>0 C_d>0, следовательно 9^d·a_0<2^W·a_d. Доказательство индукцией: умножаем равенство предыдущего префикса на 9 и прибавляем 2^{V_i}; это ровно следующее равенство. Формально подтверждено для произвольной конечной длины. Оценка не ограничивает W и не решает исходную гипотезу.']
        if v.get('chain_regression',{}).get('status')=='complete':
            out+=['Проверка ошибочного контрпримера: 31→35 с показателем 3, поэтому цепочка 31→7→1 неверна. Действительная цепочка 199→7→1 с показателями 8, 6 удовлетворяет строгой оценке.']
        if v.get('chain_repeat'):
            out+=['Точное свидетельство повтора из 1: '+str(v['chain_repeat']['repeat'])]
        if v.get('lean_word',{}).get('status')=='lean_verified':
            out+=['## Необходимый и достаточный критерий конечного пути',
                  'Для положительных нечётных m,y и любого конечного слова положительных показателей, равенство 2^W·y=9^d·m+C_d равносильно существованию точной цепочки из m в y с этими показателями. Достаточность формально подтверждена для произвольной длины.',
                  'Идея доказательства: из равенства для последнего шага следует 2^{V_{d−1}}(2^{v_{d−1}}y−1)=9(9^{d−1}m+C_{d−1}). Девять взаимно просто с двойкой, поэтому z=(2^{v_{d−1}}y−1)/9 — положительное нечётное целое. Сокращение даёт равенство для префикса из m в z. Индукция восстанавливает его, а нечётность y подтверждает точный последний показатель.']
        if all(v.get(key,{}).get('status')=='lean_verified' for key in ('lean_word','lean_pair','lean_chain')):
            out+=['## Эквивалентная диофантова задача о достижимом цикле',
                  'Возьмём префикс u длины p и непустое слово цикла w длины k, все показатели положительны. Обозначим U=Σu, W=Σw, A=C(u), B=C(w), N=9^p+A, D=2^W−9^k.',
                  'Орбита из 1 повторяется тогда и только тогда, когда для некоторой пары таких слов D·N=2^U·B.',
                  'Необходимость следует из формул пути 1→a и a→a. Для достаточности B положительно и нечётно, N положительно; равенство вынуждает D положительно и нечётно. Формально подтверждённое сокращение даёт положительное нечётное a, N=2^U·a и B=D·a. Достаточность конечного слова восстанавливает оба пути. Таким образом, остаётся доказать невозможность равенства для всех пар или предъявить одну точную пару. Эквивалентная формулировка не является решением.']
        if v.get('pair_repeat'):
            out+=['Точное свидетельство повтора по паре слов: '+str(v['pair_repeat']['repeat'])]
        r=v.get('invariant_search',{})
        if r.get('rows'):
            out+=['## Индуктивные инварианты',
                  'Область D: положительные нечётные числа, не кратные 3. Ребро r→s по модулю M означает существование n∈D с n mod M=r и T(n) mod M=s. Это абстрактный переход, а не доказательство достижимости конкретного n из 1.',
                  'Для нечётного M каждое v≥1 реализуемо при заданном r по китайской теореме об остатках; целевой остаток зависит от v по периоду 2^v mod M. Для M=2^k при v<k перебираются все подъёмы исходного класса, а при v≥k любой нечётный целевой класс реализуется уже при v=k. Таким образом, охвачены неограниченные показатели. Каждое ребро проверено точной арифметикой.',
                  f"Исследовано модулей: {r['moduli_checked']}; рёбер: {r['edges_checked']}; строгих индуктивных остаточных инвариантов: {r['strict_invariants']}; опровергнуто одиночных исключений класса (кроме начального): {r['rejected_single_omissions']}.",
                  'Модуль; число классов области; размер наименьшего замыкания из 1:']
            out += [f"{row['modulus']}; {row['domain_classes']}; {len(row['closure'])}" for row in r['rows']]
            out+=['Наименьшее замыкание обязано содержаться в любом индуктивном множестве классов с началом 1. Если оно равно всей области, строгого остаточного инварианта для данного модуля нет. Это не исключает инварианты, зависящие от размера, истории или иных структур.']
        out+=['## Источники','Условие задачи: '+COLLATZ9_SOURCE,'Связанная работа '+COLLATZ9_RELATED+' рассматривает другую рекурсию floor(√2*n+4), а не 9n+1.']
    if job.get('sources'):
        out+=['## Материалы поиска (выдержки; содержание требует проверки)']
        for row in job['sources']:out+=[row['title']+': '+row['url'],row['excerpt']]
    if job.get('plan'):out+=['## План исследования',job['plan']]
    hist=job.get('history',[])
    for i,row in enumerate(hist):
        if row['role']=='plan':continue
        name={'solver':'Попытка решения (кандидат)','critic':'Критический разбор','synthesis':'Итог исследовательской сессии (кандидат)'}.get(row['role'],'Исследовательская заметка')
        out+=[f'## {name}',row['text']]
        claims=row.get('claim_audit',{}).get('claims',[])
        for c in claims:
            raw=c.get('claim')
            if not isinstance(raw,dict):continue
            premises=', '.join(relation(a) for a in raw.get('assume',[]))
            stmt=(premises+' ⇒ ' if premises else '')+relation(raw)
            state={'lean_verified':'Формально подтверждено при данных предпосылках','counterexample':'Найден контрпример'}.get(c['status'],'Не подтверждено')
            out+=[f"{c.get('id','Лемма')}: {stmt}. {state}."+(' Свидетель: '+str(c.get('witness')) if c.get('witness') is not None else '')]
        if 'chain_audit' in row:
            out+=['Числовые контрпримеры без проверенного конкретного свидетельства не подтверждены.']
        for c in row.get('chain_audit',{}).get('claims',[]):
            state={'invalid_path':'Путь неверен; контрпример отвергнут','not_counterexample':'Не опровергает заявленную лемму','path_verified':'Конкретный путь подтверждён','orbit_repeat_verified':'Точный повтор из 1 подтверждён'}.get(c.get('status'),'Не подтверждено')
            out+=[f"Цепочка {c.get('id','')}: {c.get('start','?')} → {c.get('end','?')}, показатели {c.get('valuations',[])}. {state}."]
            if c.get('first_mismatch'):
                w=c['first_mismatch']
                if 'actual_next' in w:out+=[f"Первый неверный шаг {w['step']}: {w['n']} → {w['actual_next']}, действительный показатель {w['actual_v']}."]
                else:out+=[f"Действительный конечный член: {w.get('actual_end')}."]
        for c in row.get('pair_audit',{}).get('claims',[]):
            result={'pair_rejected':'Точное диофантово равенство не выполнено','orbit_repeat_verified':'Точный повтор из 1 подтверждён'}.get(c.get('status'),'Не подтверждено')
            out+=[f"Пара {c.get('id','')}: префикс {c.get('prefix',[])}, цикл {c.get('cycle',[])}. {result}."]
        for c in row.get('invariant_audit',{}).get('claims',[]):
            state={'invariant_verified':'Индуктивность подтверждена','counterexample':'Найден контрпример'}.get(c.get('status'),'Не подтверждено')
            out+=[f"Инвариант {c.get('id','')}, модуль {c.get('modulus','?')}, классы {c.get('allowed',[])}: {state}."+(' Свидетель: '+str(c.get('witness')) if c.get('witness') else '')]
    if job['mode']!='identity':
        out+=['## Независимая проверка',
              'Отдельная рецензия другой моделью сохранена; это не является доказательством.' if recent_audit(job)[1] else 'Независимая рецензия последней попытки не подтверждена.']
        if v['status']=='not_formally_verified':
            out+=['Полное формальное доказательство исходной гипотезы не получено. Проверка отдельных лемм, конечные результаты и согласие рецензентов не подтверждают бесконечное утверждение.']
    out+=['## Ограничения','Предложенные рассуждения и их соответствие формализованным утверждениям требуют независимой проверки. Авторство и новизна научных результатов подлежат отдельной проверке.']
    return '\n\n'.join(t for s in out if (t:=scientific_text(s)))

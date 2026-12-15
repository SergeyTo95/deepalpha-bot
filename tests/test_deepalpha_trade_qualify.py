import datetime as dt
import json
import shutil
import subprocess

import pytest

from scripts import deepalpha_trade_qualify as q


def fixture_bars():
    first = int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    prices = [150 + index / 3 + (-1)**(index // 14) * index / 4 for index in range(150)]
    return [(first + index * q.DAY, prices[index-1] if index else close, close)
            for index, close in enumerate(prices)]


def to_csv(rows):
    return ','.join(q.HEADER) + '\n' + '\n'.join(
        f'{ts},{op},{max(op, close)},{min(op, close)},{close},1' for ts, op, close in rows)


def test_validate_closed_utc_and_gaps(tmp_path):
    rows = fixture_bars()
    path = tmp_path / 'candles.csv'
    path.write_text(to_csv(rows), encoding='utf-8')
    assert q.load_csv(path, rows[-1][0] + q.DAY) == rows
    with pytest.raises(ValueError, match='consecutive, closed'):
        q.load_csv(path, rows[-1][0])
    path.write_text(to_csv(rows[:50] + rows[51:]), encoding='utf-8')
    with pytest.raises(ValueError, match='consecutive, closed'):
        q.load_csv(path, rows[-1][0] + q.DAY)


def test_bt_ties_out_to_js_and_holdout_is_chronological():
    pytest.importorskip('bt')
    pytest.importorskip('ffn')
    if not shutil.which('node'):
        pytest.skip('Node unavailable to tie out Trading Lab')
    rows = fixture_bars()
    script = '''
      import {backtest} from './desktop/web/finance-trading-engine.mjs';
      const bins = JSON.parse(process.argv[1]);
      const candles = bins.map(([time, open, close])=>({time,open,close,high:Math.max(open,close),low:Math.min(open,close),volume:1}));
      console.log(JSON.stringify(backtest({candles,interval:1440,strategy:'trend',capital:10000})));'''
    common = dict(capital=10000, fee_bps=10, slip_bps=10)
    actual = q.qualify(rows, **common)
    js = json.loads(subprocess.check_output(['node', '--input-type=module', '-e', script, json.dumps(rows)]))
    assert actual['holdout_start_utc_epoch'] == js['splitTime']
    for left, right in [('history', 'history'), ('holdout', 'test'), ('lab_benchmark_holdout', 'benchmark')]:
        a, b = actual[left], js[right]
        assert a['ending_capital'] == pytest.approx(b['endingCapital'], abs=1e-7)
        assert a['max_open_close_drawdown_pct'] == pytest.approx(b['maxDrawdownPercent'], abs=1e-8)
        assert a['trades'] == len(b['trades'])
        assert a['fees_paid_excludes_slippage'] == pytest.approx(b['feesPaid'], abs=1e-8)
    split = len(rows) * 7 // 10
    changed = rows[:split] + [(ts, 0.6*op, 0.6*close) for ts, op, close in rows[split:]]
    assert q.qualify(changed, **common)['history'] == actual['history']
    assert actual['annualization'] == 365

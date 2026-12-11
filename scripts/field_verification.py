#!/usr/bin/env python3
"""End-to-end field verification for the Sortfolio shift-opening chain.

Run from the repository root with an isolated interpreter:

    python3 -I scripts/field_verification.py [--db var/field-check.db]

The script never imports anything but the standard library and the local
sortfolio package (located relative to this file). All inspection payloads
are built in-memory; the only artifact on disk is the SQLite shift ledger.
It exits non-zero if any expectation fails.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from sortfolio.counter import Counter          # noqa: E402
from sortfolio.counter.simulate import chunks  # noqa: E402
from sortfolio.logbook import TrayLog          # noqa: E402

GENERATION = 'g-field'
FEATURES = ['seam', 'tear']


def row(event, label, weight, tags, state='train'):
    return {'event': event, 'generation': GENERATION, 'state': state,
            'label': label, 'weight': weight, 'tags': tags}


# Seam alone is strongly discriminative, so paper tickets route on real data.
ROWS = [
    row('h1', 'hold', 3, ['seam', 'tear']),
    row('h2', 'hold', 2, ['seam']),
    row('h3', 'hold', 1, ['tear']),
    row('r1', 'release', 1, ['seam']),
    row('r2', 'release', 4, []),
    row('r3', 'release', 3, ['tear']),
    row('pad', None, 0, [], state='pad'),
]


def uneven_shards():
    """The same re-inspection batch cut into uneven files with a legal re-send."""
    return [
        {'key': 'night-machine-1', 'rows': [ROWS[0], ROWS[1]]},
        {'key': 'night-machine-2', 'rows': [ROWS[2], ROWS[3], ROWS[1]]},  # h2 legal duplicate
        {'key': 'night-machine-3', 'rows': [ROWS[4], ROWS[5]]},
        {'key': 'night-machine-4', 'rows': [ROWS[6]]},
    ]


def full_ticket(cart, present):
    return {'cart': cart, 'mode': 'qr', 'observed': ['seam', 'tear'], 'present': list(present)}


def paper_ticket(cart, present):
    return {'cart': cart, 'mode': 'paper', 'observed': ['seam'], 'present': list(present)}


def heading(text):
    print(f'\n=== {text} ===')


def check(label, condition, detail=''):
    status = 'PASS' if condition else 'FAIL'
    print(f'[{status}] {label}' + (f' :: {detail}' if detail else ''))
    if not condition:
        raise SystemExit(f'field verification failed: {label}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default=None)
    options = parser.parse_args()
    work = Path(options.db) if options.db else Path(tempfile.mkdtemp()) / 'field-check.db'
    work.parent.mkdir(parents=True, exist_ok=True)
    counter = Counter(TrayLog(work))

    heading('1. 整包与不均匀拆片拟合出完全相同的判定卡')
    whole = {'generation': GENERATION, 'features': FEATURES, 'shards': chunks(ROWS, 7)}
    split = {'generation': GENERATION, 'features': FEATURES, 'shards': uneven_shards()}
    model_whole = counter.do('fit', whole)
    model_split = counter.do('fit', split)
    check('整包与拆片模型精确相等', model_whole == model_split, json.dumps(model_split['conditional']))
    check('类质量按整单权重只计一次', model_split['class_mass'] == {'hold': 6, 'release': 8})
    check('witness/pad 未混入训练', model_split['conditional']['hold']['seam'] == '3/4')
    print('模型精确值:', json.dumps(model_split, ensure_ascii=False))

    # A changed value under a known event id must still be refused.
    conflict = {'generation': GENERATION, 'features': FEATURES,
                'shards': split['shards'] + [{'key': 'rogue', 'rows': [dict(ROWS[1], weight=99)]}]}
    try:
        counter.do('fit', conflict)
        raise SystemExit('field verification failed: conflicting event was accepted')
    except ValueError as exc:
        check('同 ID 异值冲突继续拒绝', 'conflicting event h2' in str(exc), str(exc))

    heading('2. 同一班次用两套载体分别验卡、扫描并读回（两载体同到的班）')
    quality = [
        {'cart': 'qa-hold', 'observed': FEATURES, 'present': ['seam', 'tear'], 'expected': 'hold'},
        {'cart': 'qa-release', 'observed': FEATURES, 'present': [], 'expected': 'release'},
    ]
    pending = [
        paper_ticket('old-clean', []),       # seam checked absent -> restock on paper
        paper_ticket('old-seam-hit', ['seam']),  # seam hit -> quarantine on paper
        full_ticket('new-bad', ['seam', 'tear']),   # full evidence -> quarantine on qr
        full_ticket('new-good', []),              # full clean -> restock on qr
    ]
    opening_request = {'shift': 'day-1', 'model': model_split, 'quality': quality, 'pending': pending}
    opened = counter.do('open-shift', opening_request)
    choice = opened['opening']['selection']
    check('程序自动选定载体（打平偏向 qr）', opened['opening']['mode'] == 'qr',
          f"options={[(o['mode'], o['automatic_count']) for o in choice['options']]}")
    check('保住的现场动作可追溯',
          {r['cart'] for r in choice['preserved_actions']} == {'new-bad', 'new-good'})
    check('另一类票明确交给人工台',
          {r['cart'] for r in choice['deferred_to_manual']} == {'old-clean', 'old-seam-hit'})
    check('开班依据重启前已落盘', counter.do('shift-opening', {'shift': 'day-1'})['shift'] == 'day-1')

    # QR carrier: new tickets move automatically; old paper tickets are visibly manual.
    qr_bad = counter.do('scan', dict(full_ticket('new-bad', ['seam', 'tear']), shift='day-1'))
    qr_good = counter.do('scan', dict(full_ticket('new-good', []), shift='day-1'))
    old_manual = counter.do('scan', dict(paper_ticket('old-clean', []), shift='day-1'))
    check('全项新票自动隔离', qr_bad['belt'] == 'quarantine-lane', qr_bad['odds'])
    check('全项新票自动回库', qr_good['belt'] == 'restock-belt', qr_good['odds'])
    check('老票在 qr 读板下转人工且回执可见', old_manual['belt'] == 'review-cart'
          and old_manual['reason'] == 'carrier-unavailable'
          and old_manual['mode'] == 'paper' and old_manual['reader_mode'] == 'qr')
    check('read 与 scan 共用同一份精确结果',
          counter.do('read', {'shift': 'day-1', 'cart': 'new-bad'}) == qr_bad)
    check('同一票重扫不派第二次',
          counter.do('scan', dict(full_ticket('new-bad', ['seam', 'tear']), shift='day-1')) == qr_bad)

    # The same pending batch under a paper card in a different shift: old tickets automatic.
    paper_shift = {'shift': 'day-1-paper', 'mode': 'paper', 'model': model_split}
    counter.do('seal', paper_shift)
    old_clean = counter.do('scan', dict(paper_ticket('old-clean', []), shift='day-1-paper'))
    old_hit = counter.do('scan', dict(paper_ticket('old-seam-hit', ['seam']), shift='day-1-paper'))
    new_manual = counter.do('scan', dict(full_ticket('new-bad', ['seam', 'tear']), shift='day-1-paper'))
    check('纸票卡自动回库已查无老票', old_clean['belt'] == 'restock-belt', old_clean['odds'])
    check('纸票卡自动隔离缝口异常老票', old_hit['belt'] == 'quarantine-lane', old_hit['odds'])
    check('新票在纸票读板下转人工', new_manual['belt'] == 'review-cart'
          and new_manual['reason'] == 'carrier-unavailable')

    heading('3. 确定模型扫描旧纸票：已查无 vs 根本没查的迹象对去向的影响')
    paper_card = {'shift': 'paper-evidence', 'mode': 'paper', 'model': model_split}
    counter.do('seal', paper_card)
    seam_absent = counter.do('scan', {
        'shift': 'paper-evidence', 'cart': 'p-checked-clean', 'mode': 'paper',
        'observed': ['seam'], 'present': []})
    seam_present = counter.do('scan', {
        'shift': 'paper-evidence', 'cart': 'p-seam-hit', 'mode': 'paper',
        'observed': ['seam'], 'present': ['seam']})
    check('纸票回执只含 seam 一个因子（tear 根本没查，不乘因子）',
          [f['tag'] for f in seam_absent['factors']] == ['seam']
          and [f['tag'] for f in seam_present['factors']] == ['seam'])
    check('已查无 seam 走回库带', seam_absent['belt'] == 'restock-belt', seam_absent['odds'])
    check('已查有 seam 走隔离道', seam_present['belt'] == 'quarantine-lane', seam_present['odds'])
    check('未检查的 tear 没有出现在任何因子中',
          all(f['tag'] != 'tear' for f in seam_absent['factors'] + seam_present['factors']))

    # Contrast: the same seam-present cart fully checked on a QR reader lets an
    # actively-checked negative tear pull the score, while an omitted tear never would.
    counter.do('seal', {'shift': 'qr-evidence', 'mode': 'qr', 'model': model_split})
    full_negative_tear = counter.do('scan', {
        'shift': 'qr-evidence', 'cart': 'q-seam-yes-tear-no', 'mode': 'qr',
        'observed': ['seam', 'tear'], 'present': ['seam']})
    check('全项已查无 tear 主动乘未命中似然比',
          [f['tag'] for f in full_negative_tear['factors']] == ['seam', 'tear']
          and full_negative_tear['belt'] == 'review-cart', full_negative_tear['odds'])

    heading('4. 跨班换卡后按原班号复查旧回执')
    before = counter.do('read', {'shift': 'day-1-paper', 'cart': 'old-clean'})
    counter.do('seal', {'shift': 'day-2', 'mode': 'qr', 'model': model_split})
    counter.do('scan', dict(full_ticket('day2-cart', ['seam', 'tear']), shift='day-2'))
    after = counter.do('read', {'shift': 'day-1-paper', 'cart': 'old-clean'})
    check('换班换卡后旧班回执不变', before == after and after['shift'] == 'day-1-paper')
    old_report = counter.do('floor-report', {'shift': 'day-1-paper'})
    check('旧班现场报表仍按原封卡读回', old_report['card']['header'] == 'SEAM')
    new_report = counter.do('floor-report', {'shift': 'day-2'})
    check('新班报表使用新封卡', new_report['card']['header'] == 'FULL')

    heading('5. 质检失败不占用班次')
    bad_quality = [dict(quality[0]), dict(quality[1], cart='qa-release', present=['seam', 'tear'])]
    try:
        counter.do('open-shift', {'shift': 'rejected-day', 'model': model_split,
                                  'quality': bad_quality, 'pending': pending})
        raise SystemExit('field verification failed: bad QC sheet was sealed')
    except ValueError as exc:
        check('不合格质检单被拒绝', 'quality control' in str(exc), str(exc))
    try:
        counter.do('card', {'shift': 'rejected-day'})
        raise SystemExit('field verification failed: rejected opening occupied the shift')
    except Exception as exc:
        check('被拒班次查不到封卡', type(exc).__name__ == 'Unknown')

    heading(f'全部现场验证通过，台账位于 {work}')
    print('复跑方式:')
    print('  本机单测 : PYTHONPATH=src python3 -m unittest discover -s tests -v')
    print(f'  CLI 复跑 : PYTHONPATH=src python3 -I {Path(__file__).relative_to(Path.cwd())} --db {work}')
    print('  HTTP 复跑: PYTHONPATH=src python3 -m sortfolio serve  # 然后 POST /api/open-shift 等动作')


if __name__ == '__main__':
    main()

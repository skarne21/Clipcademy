"""Runs one benchmark case against one adapter and checks every expectation.

A case is a list of steps. Each step calls one adapter operation (`op`) with `args`, may save values from the
observation for later steps (`save`), and checks expectations (`expect`). `foreach` runs the same op once per
override and checks the expectations on each run. `$name` anywhere in args or expected values is replaced by a
saved value. A step marked `"setup": true` aborts the case if it fails, because later steps depend on it.
"""
import copy
import json
import re
import time
import traceback
from pathlib import Path

MISSING = object()
CASES = Path(__file__).resolve().parent.parent / 'cases'


def load_cases(pattern=None):
    cases = []
    for path in sorted(CASES.glob('BM-*.json')):
        case = json.loads(path.read_text(encoding='utf-8'))
        case['_path'] = str(path)
        if pattern is None or re.search(pattern, case['id']):
            cases.append(case)
    return cases


# ---------- paths and substitution ----------

_TOKEN = re.compile(r'([^.\[\]]+)|\[(\*|\d+)\]')


def resolve(obj, path):
    """`body.items[*].code` style lookup; [*] maps over a list. Returns MISSING when absent."""
    if path in ('', '.'):
        return obj
    parts = [m.group(1) or m.group(2) for m in _TOKEN.finditer(path)]

    def walk(cur, rest):
        if not rest:
            return cur
        head, tail = rest[0], rest[1:]
        if head == '*':
            if not isinstance(cur, list):
                return MISSING
            return [walk(x, tail) for x in cur]
        if isinstance(cur, list) and head.isdigit():
            i = int(head)
            return walk(cur[i], tail) if i < len(cur) else MISSING
        if isinstance(cur, dict) and head in cur:
            return walk(cur[head], tail)
        return MISSING
    return walk(obj, parts)


def substitute(value, saved):
    if isinstance(value, str):
        if value.startswith('$') and value[1:] in saved:
            return copy.deepcopy(saved[value[1:]])
        return re.sub(r'\$\{(\w+)\}', lambda m: str(saved.get(m.group(1), m.group(0))), value)
    if isinstance(value, list):
        return [substitute(v, saved) for v in value]
    if isinstance(value, dict):
        return {k: substitute(v, saved) for k, v in value.items()}
    return value


def _flat_text(value):
    return json.dumps(value, ensure_ascii=False, default=str).lower() if value is not MISSING else ''


# ---------- expectations ----------

def check(op, actual, expected):
    """(passed, reason)."""
    if op == 'exists':
        return actual is not MISSING and actual is not None, 'missing'
    if op == 'absent':
        return actual is MISSING or actual is None, 'present'
    if op == 'nowhere':  # deep search: no key or value contains the needle(s) (case-insensitive)
        needles = expected if isinstance(expected, list) else [expected]
        text = _flat_text(actual)
        hits = [n for n in needles if str(n).lower() in text]
        return not hits, f'found {hits}'
    if actual is MISSING:
        return False, 'missing'
    try:
        if op == 'eq':
            return actual == expected, ''
        if op == 'ne':
            return actual != expected, ''
        if op == 'in':
            return actual in expected, ''
        if op == 'not_in':
            return actual not in expected, ''
        if op == 'lt':
            return actual < expected, ''
        if op == 'lte':
            return actual <= expected, ''
        if op == 'gt':
            return actual > expected, ''
        if op == 'gte':
            return actual >= expected, ''
        if op == 'truthy':
            return bool(actual), ''
        if op == 'falsy':
            return not actual, ''
        if op == 'len_eq':
            return len(actual) == expected, f'len {len(actual)}'
        if op == 'len_gte':
            return len(actual) >= expected, f'len {len(actual)}'
        if op == 'contains':
            return expected in actual, ''
        if op == 'not_contains':
            return expected not in actual, ''
        if op == 'all_in':
            return isinstance(actual, list) and bool(actual) and all(a in expected for a in actual), ''
        if op == 'all_eq':
            return isinstance(actual, list) and bool(actual) and all(a == expected for a in actual), ''
        if op == 'disjoint':
            return isinstance(actual, list) and not (set(map(str, actual)) & set(map(str, expected))), ''
        if op == 'unique':
            return isinstance(actual, list) and len(actual) == len(set(map(str, actual))), ''
    except TypeError as err:
        return False, f'type error: {err}'
    raise ValueError(f'unknown expectation op {op!r}')


# ---------- running ----------

def run_case(case, adapter):
    saved, results, notes = {}, [], []
    started = time.monotonic()
    crashes, unsupported, exception = 0, set(), None
    aborted_by = None
    adapter.start(case)
    try:
        for n, step in enumerate(case['steps'], 1):
            sid = step.get('id', f's{n}')
            expects = step.get('expect', [])
            if aborted_by:
                for e in expects:
                    results.append(_result(case, sid, e, False, MISSING, f'not run: setup step {aborted_by} failed', 'blocked'))
                continue
            runs = [substitute({**step.get('args', {}), **o}, saved) for o in step['foreach']] if 'foreach' in step \
                else [substitute(step.get('args', {}), saved)]
            step_ok = True
            for i, args in enumerate(runs):
                t0 = time.monotonic()
                try:
                    obs = adapter.op(step['op'], args)
                except Exception as err:  # an adapter/system exception is a crash, never a pass
                    obs = {'exception': f'{type(err).__name__}: {err}', 'trace': traceback.format_exc()[-1500:]}
                obs['wall_seconds'] = round(time.monotonic() - t0, 3)
                kind = None
                if 'unsupported' in obs:
                    unsupported.add(step['op'])
                    kind = 'unsupported'
                elif 'exception' in obs or (isinstance(obs.get('status'), int) and obs['status'] >= 500):
                    crashes += 1
                    kind = 'crash'
                label = sid if len(runs) == 1 else f'{sid}[{i}]'
                for e in expects:
                    e = substitute(e, saved)
                    actual = resolve(obs, e['path'])
                    if kind == 'unsupported':
                        passed, reason = False, f"unsupported: {obs['unsupported']}"
                    else:
                        passed, reason = check(e['op'], actual, e.get('value'))
                    results.append(_result(case, label, e, passed, actual, reason, kind))
                    step_ok &= passed
                for name, path in (step.get('save') or {}).items():
                    value = resolve(obs, path)
                    if value is not MISSING:
                        saved[name] = value
                if obs.get('note'):
                    notes.append(f"{label}: {obs['note']}")
            if step.get('setup') and not step_ok:
                aborted_by = sid
    except Exception as err:
        exception = f'{type(err).__name__}: {err}'
    finally:
        try:
            adapter.stop()
        except Exception:
            pass
    failed = [r for r in results if not r['passed']]
    if exception:
        outcome = 'CRASH'
    elif not failed:
        outcome = 'PASS'
    elif crashes:
        outcome = 'CRASH'
    elif all(r['kind'] in ('unsupported', 'blocked') for r in failed) and unsupported:
        outcome = 'UNSUPPORTED'
    else:
        outcome = 'FAIL'
    return {'id': case['id'], 'title': case['title'], 'severity': case['severity'], 'lenses': case['lenses'],
            'mandates': case.get('mandates', []), 'outcome': outcome, 'assertions': results,
            'assertions_passed': len(results) - len(failed), 'assertions_total': len(results),
            'crashes': crashes, 'unsupported_ops': sorted(unsupported), 'exception': exception, 'notes': notes,
            'wall_seconds': round(time.monotonic() - started, 3)}


def _result(case, step, e, passed, actual, reason, kind):
    if actual is MISSING:
        shown = '<missing>'
    else:
        shown = json.dumps(actual, default=str)
        shown = shown if len(shown) <= 300 else shown[:300] + '…'
    return {'step': step, 'id': e.get('id', ''), 'desc': e.get('desc', ''), 'path': e['path'], 'op': e['op'],
            'expected': e.get('value'), 'actual': shown, 'passed': bool(passed), 'reason': '' if passed else reason,
            'tags': e.get('tags', []), 'kind': kind}


def timeout_result(case, seconds):
    total = sum(max(1, len(s.get('foreach', [0]))) * len(s.get('expect', [])) for s in case['steps'])
    return {'id': case['id'], 'title': case['title'], 'severity': case['severity'], 'lenses': case['lenses'],
            'mandates': case.get('mandates', []), 'outcome': 'TIMEOUT', 'assertions': [], 'assertions_passed': 0,
            'assertions_total': total, 'crashes': 0, 'unsupported_ops': [], 'notes': [],
            'exception': f'case did not finish within {seconds}s (hang/deadlock)', 'wall_seconds': seconds}

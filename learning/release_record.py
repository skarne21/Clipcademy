"""B4: write the release record for one build: commit, build ID, every gate's pass/fail/skip, and the smoke result.

Gates a machine cannot run (real phones, the live provider canary, a restore rehearsal on pilot data, a named on-call
person) are listed as "needs a person" until someone records them, so nothing is silently counted as passed.

    python3 learning/release_record.py --out release-evidence/record --gate python=success --gate browser=failure \\
        --smoke release-evidence/smoke.json [--build-id ...] [--deployed-url ...]
Writes record.json and record.md.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTCOMES = {'success': 'pass', 'failure': 'fail', 'cancelled': 'skip', 'skipped': 'skip', 'pass': 'pass',
            'fail': 'fail', 'skip': 'skip'}
HUMAN_GATES = [
    ('privacy_gate_approved', 'Completed pilot privacy gate with named reviewer, evidence, and date'),
    ('real_device_ios_safari', 'Real iPhone, Safari: sound, captions, safe areas, failed-playback recovery'),
    ('real_device_android_chrome', 'Real Android phone, Chrome: sound, captions, safe areas, failed-playback recovery'),
    ('provider_failure_canary', 'Live provider 429 and failed render against an isolated draft (Member A, A4)'),
    ('restore_rehearsal_on_pilot_copy', 'backup.py restore + verify on a copy of pilot data, timed'),
    ('on_call_owner', 'Named on-call person and recovery target for the study window'),
    ('deployed_teacher_flow', 'One full teacher flow on the deployed build'),
]


def commit():
    if os.environ.get('GITHUB_SHA'):
        return os.environ['GITHUB_SHA']
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def human_gate_passed(value, *, require_evidence=False):
    """Accept the documented `pass: reviewer, date, evidence` form, not empty placeholders."""
    status, separator, evidence = str(value or '').partition(':')
    evidence = evidence.strip()
    fields = [field.strip() for field in evidence.split(',')]
    return (separator == ':' and status.strip().casefold() == 'pass' and bool(evidence)
            and all(fields) and '<' not in evidence and '>' not in evidence
            and (not require_evidence or len(fields) >= 3))


def build(gates, smoke_path=None, build_id=None, deployed_url=None, human=None):
    smoke = None
    if smoke_path and Path(smoke_path).is_file():
        smoke = json.loads(Path(smoke_path).read_text(encoding='utf-8'))
    run = (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
           if os.environ.get('GITHUB_RUN_ID') else None)
    automated = {name: OUTCOMES.get(outcome, 'skip') for name, outcome in gates.items()}
    people = {key: (human or {}).get(key, 'needs a person') for key, _ in HUMAN_GATES}
    return {
        'commit': commit(), 'build_id': build_id or os.environ.get('CLIPCADEMY_BUILD_ID'), 'ci_run': run,
        'deployed_url': deployed_url, 'recorded_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'automated_gates': automated,
        'smoke': {'ok': smoke['ok'], 'url': smoke['url'], 'class_code': smoke['class_code'],
                  'failed': [c['check'] for c in smoke['checks'] if not c['ok']]} if smoke else 'not run',
        'human_gates': people,
        'releasable': all(v == 'pass' for v in automated.values()) and bool(smoke and smoke['ok'])
                      and all(human_gate_passed(v, require_evidence=(key == 'privacy_gate_approved'))
                              for key, v in people.items()),
        'incidents': [],
    }


def markdown(record):
    labels = dict(HUMAN_GATES)
    lines = ['# Release record', '', f"- Commit: `{record['commit']}`", f"- Build ID: {record['build_id'] or 'not set'}",
             f"- CI run: {record['ci_run'] or 'local'}", f"- Deployed URL: {record['deployed_url'] or 'not deployed'}",
             f"- Recorded: {record['recorded_at']}", f"- Releasable: **{'yes' if record['releasable'] else 'no'}**", '',
             '## Automated gates', '', '| Gate | Result |', '|---|---|']
    lines += [f'| {k} | {v} |' for k, v in record['automated_gates'].items()]
    smoke = record['smoke']
    lines += ['', '## Smoke check', '',
              'not run' if smoke == 'not run' else f"{'passed' if smoke['ok'] else 'FAILED'} on {smoke['url']} "
              f"(class {smoke['class_code']})" + (f"; failed: {', '.join(smoke['failed'])}" if smoke['failed'] else '')]
    lines += ['', '## Gates that need a person', '', '| Gate | What | Result |', '|---|---|---|']
    lines += [f'| {k} | {labels[k]} | {v} |' for k, v in record['human_gates'].items()]
    lines += ['', '## Incidents', '', 'None recorded.' if not record['incidents'] else '']
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--out', required=True, help='path without extension; writes .json and .md')
    parser.add_argument('--gate', action='append', default=[], help='name=success|failure|skipped (repeatable)')
    parser.add_argument('--human', action='append', default=[], help='gate=pass|fail plus who/when, after a person did it')
    parser.add_argument('--smoke')
    parser.add_argument('--build-id')
    parser.add_argument('--deployed-url')
    args = parser.parse_args(argv)
    gates = dict(g.split('=', 1) for g in args.gate)
    human = dict(g.split('=', 1) for g in args.human)
    record = build(gates, args.smoke, args.build_id, args.deployed_url, human)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix('.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    out.with_suffix('.md').write_text(markdown(record), encoding='utf-8')
    print(markdown(record))
    return 0


if __name__ == '__main__':
    sys.exit(main())

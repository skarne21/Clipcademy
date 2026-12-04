"""B6: preflight and smoke check for a running ClipCademy server (local, staging or the showcase host).

Checks the pages, the teacher lock, a class route, every published clip (byte-range playback) and its captions, and,
when run on the server itself, the persistent data folder. Each failure says what to do next. It never reads, sends or
prints API keys or the teacher password, and makes no Gemini or ElevenLabs call.

    python3 learning/preflight.py --url http://localhost:8000 --code TRYME2
    python3 learning/preflight.py --url https://your-host --code TRYME2 --data /data --json release-evidence/smoke.json
    python3 learning/preflight.py --refresh --url https://your-host --json release-evidence/refresh-cutover.json
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin

MIN_FREE_MB = 500


def fetch(url, method='GET', headers=None, timeout=15):
    """(status, headers, body bytes); HTTP errors are results, not exceptions."""
    req = urllib.request.Request(url, method=method, headers={'User-Agent': 'clipcademy-preflight', **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, dict(res.headers), res.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class Report:
    def __init__(self):
        self.checks = []

    def add(self, name, ok, detail='', fix=''):
        self.checks.append({'check': name, 'ok': bool(ok), 'detail': detail, **({} if ok else {'fix': fix})})
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f' ({detail})' if detail else '') + ('' if ok else f'\n      -> {fix}'),
              flush=True)
        return ok

    @property
    def ok(self):
        return all(c['ok'] for c in self.checks)


def check_server(base, code, report):
    for page in ('home.html', 'class.html', 'teach.html'):
        try:
            status, headers, body = fetch(urljoin(base, page))
        except OSError as e:
            report.add(f'GET /{page}', False, type(e).__name__,
                       'the server is not reachable: start it (python3 learning/server.py) and check --url')
            return None
        report.add(f'GET /{page}', status == 200 and b'<' in body[:200], f'HTTP {status}',
                   'build the web pages (cd web && npm ci && npm run build) or set CLIPCADEMY_WEB_DIST')
    status, _, body = fetch(urljoin(base, 'teacher/courses'))
    report.add('teacher pages need the password', status == 401, f'HTTP {status}',
               'teacher routes answered without a password: check the server version and CLIPCADEMY_TEACHER_TOKEN')
    if status == 401 and b'teacher pages are off' in body:
        report.add('teacher password is configured', False, 'teacher pages are locked',
                   'set CLIPCADEMY_TEACHER_TOKEN on the server so teachers can sign in')
    status, _, body = fetch(urljoin(base, f'courses/{code}'))
    try:
        course = json.loads(body)
    except ValueError:
        course = {}
    if not report.add(f'class {code} is published', status == 200 and course.get('objectives'), f'HTTP {status}',
                      f'seed the demo (python3 learning/demo.py reset --data <CLIPCADEMY_DATA> --reviewer ...) or '
                      f'publish a reviewed draft for class {code}'):
        return None
    report.add(f'class {code} has questions', all(o.get('questions') for o in course['objectives']),
               f"{len(course['objectives'])} topics", 'every topic needs at least one required question; regenerate or reseed')
    return course


def check_media(base, course, report):
    clips = [c for o in course['objectives'] for c in o.get('clips', []) + list(o.get('followups', {}).values())]
    bad_video, bad_captions = [], []
    for clip in clips:
        status, headers, body = fetch(urljoin(base, clip['video_url'].lstrip('/')), headers={'Range': 'bytes=0-1023'})
        ctype = headers.get('Content-Type', '')
        if status != 206 or not ctype.startswith('video/') or not headers.get('Content-Range') or not body:
            bad_video.append(f"{clip['variant_id']}: HTTP {status} {ctype}")
        status, headers, body = fetch(urljoin(base, clip['captions_url'].lstrip('/')))
        if status != 200 or not body.lstrip(b'\xef\xbb\xbf').startswith(b'WEBVTT'):
            bad_captions.append(f"{clip['variant_id']}: HTTP {status}")
    report.add(f'{len(clips)} clips play with byte ranges', clips and not bad_video,
               '; '.join(bad_video[:5]) or f'{len(clips)} checked',
               'a clip file is missing or the host does not serve byte ranges; check the data volume is mounted '
               '(the historical 0/35 deployed-media failure) and that /course-media is routed to the app')
    report.add(f'{len(clips)} caption files load', clips and not bad_captions, '; '.join(bad_captions[:5]) or 'WEBVTT',
               'caption files are missing from the course media folder; reseed or regenerate')


def check_refresh(base, report):
    """Check public refresh API behavior and confirm the shared login is off."""
    def check(method, path, name, expected, matches, fix):
        try:
            status, _, body = fetch(urljoin(base, path), method=method)
            data = json.loads(body)
        except (OSError, ValueError) as err:
            report.add(name, False, type(err).__name__, fix)
            return
        ok = status == expected and isinstance(data, dict) and matches(data)
        report.add(name, ok, f'HTTP {status}', fix)

    def error_code(data, code):
        error = data.get('error')
        return isinstance(error, dict) and error.get('code') == code

    check('GET', 'accounts/me', 'account API requires a session', 401,
          lambda data: error_code(data, 'SESSION_REQUIRED'), 'check that the refresh account API is deployed')
    check('GET', 'classes', 'class API requires a session', 401,
          lambda data: error_code(data, 'SESSION_REQUIRED'), 'check that the refresh class API is deployed')
    check('GET', 'plans', 'Free and Coming soon plans are available', 200,
          lambda data: isinstance(data.get('plans'), list)
          and {(row.get('id'), row.get('price_label')) for row in data['plans'] if isinstance(row, dict)}
          == {('free', 'Free'), ('premium', 'Coming soon')}, 'check that the refresh catalog API is deployed')
    check('POST', 'teacher/session', 'shared teacher login is disabled', 401,
          lambda data: error_code(data, 'LEGACY_LOGIN_DISABLED'),
          'after the live staging walkthrough passes, remove CLIPCADEMY_TEACHER_TOKEN and restart the refresh server')


def check_storage(data_dir, report, min_free_mb=MIN_FREE_MB):
    data_dir = Path(data_dir)
    if not report.add('data folder exists', data_dir.is_dir(), str(data_dir),
                      'mount the persistent disk and point CLIPCADEMY_DATA at it'):
        return
    try:
        with tempfile.NamedTemporaryFile(dir=data_dir, prefix='.preflight-'):
            writable = True
    except OSError:
        writable = False
    report.add('data folder is writable', writable, '', 'give the server user write access to CLIPCADEMY_DATA')
    report.add('course database present', (data_dir / 'courses.db').is_file(), '',
               'start the server once with this CLIPCADEMY_DATA, or seed the demo, to create courses.db')
    free = shutil.disk_usage(data_dir).free // (1024 * 1024)
    report.add(f'at least {min_free_mb} MB free', free >= min_free_mb, f'{free} MB free',
               'free disk space or grow the volume: a new draft needs room beside the published class')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--url', default=os.environ.get('CLIPCADEMY_APP_URL', 'http://localhost:8000'))
    parser.add_argument('--code', default='TRYME2', help='class code to check (default: the demo class)')
    parser.add_argument('--refresh', action='store_true', help='check the account-based server after refresh cutover')
    parser.add_argument('--data', help='CLIPCADEMY_DATA folder, when running on the server')
    parser.add_argument('--min-free-mb', type=int, default=MIN_FREE_MB)
    parser.add_argument('--json', help='also write the results here (for the release record)')
    args = parser.parse_args(argv)
    base = args.url.rstrip('/') + '/'
    report = Report()
    started = time.time()
    course = None
    if args.refresh:
        check_refresh(base, report)
    else:
        course = check_server(base, args.code.upper(), report)
        if course:
            check_media(base, course, report)
    if args.data:
        check_storage(args.data, report, args.min_free_mb)
    summary = {'url': args.url, 'mode': 'refresh' if args.refresh else 'showcase',
               'class_code': None if args.refresh else args.code.upper(), 'ok': report.ok, 'checks': report.checks,
               'course_version': (course or {}).get('version'), 'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
               'seconds': round(time.time() - started, 1)}
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(f"\n{'Preflight passed' if report.ok else 'Preflight FAILED'}: "
          f"{sum(c['ok'] for c in report.checks)}/{len(report.checks)} checks")
    if args.refresh:
        print('Record live email and browser checks separately using the refresh release checklist.')
    return 0 if report.ok else 1


if __name__ == '__main__':
    sys.exit(main())

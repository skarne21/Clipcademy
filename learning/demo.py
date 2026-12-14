"""B6: a deterministic showcase class, seeded and reset without any Gemini or ElevenLabs call.

The sample course reuses the biology lessons that are already rendered in the repository (packets, questions, answer
key and clips under video/), loaded into the course platform as an ordinary published class with a fixed join code.
It goes through the same draft -> review -> publish path as a teacher's class, so the review record names the person
who checked it. Reset touches only the demo course's rows and folder; use a demo-only CLIPCADEMY_DATA for visitors.

    python3 learning/demo.py reset --data /path/to/demo-data --reviewer "Name of the person who reviewed it"
    python3 learning/demo.py reset --data ... --reviewer ... --code TRYME2    # the default code
    python3 learning/demo.py reset --data ... --reviewer ... --teacher-email prof@example.edu

With --teacher-email the demo course becomes a unit in a demo class owned by that verified teacher account, and the
class uses the same code, so signed-in students join it from the React app. Reset keeps the class and its students.

Prints the class code and the student path. It never reads or prints API keys or the teacher password.
"""
import argparse
import copy
import json
import re
import shutil
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import accounts  # noqa: E402
import courses  # noqa: E402
import grading  # noqa: E402

VIDEO = HERE.parent / 'video'
DEMO_ID = 'showcase_demo'
DEMO_TITLE = 'Sample course (demo): DNA replication and repair'
DEFAULT_CODE = 'TRYME2'
DEMO_CLASS_ID = 'showcase-demo-class'
DEMO_CLASS_NAME = 'Demo class: DNA replication and repair'
PREFIX = 'showcase-'
CHECKS = {'clips': True, 'questions': True, 'sources': True}
# Every table that holds rows for a course (Member A's versioned schema), so a reset leaves nothing behind.
TABLES = ('materials', 'jobs', 'clips', 'questions', 'drafts', 'course_versions', 'course_reviews', 'course_progress',
          'course_attempts', 'course_sessions', 'course_version_records', 'course_join_events', 'courses')


class DemoError(Exception):
    pass


def _record(topic_id, variant_id):
    """The rendered clip's record, or None if this variant was never rendered."""
    records = sorted((VIDEO / 'media').glob(f'{topic_id}.{variant_id}.*.json'))
    return json.loads(records[-1].read_text(encoding='utf-8')) if records else None


def lessons():
    """(questions, clips, media files) for the biology topics the study app marks available, in course shapes."""
    topics = json.loads((HERE / 'data' / 'topics.json').read_text(encoding='utf-8'))['topics']
    questions, clips, files = [], [], []
    for topic in (t for t in topics if t.get('availability') == 'available'):
        for objective in topic['objectives']:
            oid = objective['objective_id']
            packet = grading.PACKETS[oid]
            label = packet.get('label') or topic['label']
            retry_of = {r: m for m, info in packet['misconceptions'].items() if m for r in info['retry_question_ids']}
            ordered = packet['required_question_ids'] + [r for info in packet['misconceptions'].values()
                                                         for r in info['retry_question_ids']]
            for qid in ordered:
                q, key = grading.QUESTIONS[qid], grading.KEY[qid]
                retry = qid in retry_of
                questions.append({
                    'question_id': PREFIX + qid, 'objective_id': oid, 'objective_label': label,
                    'prompt': q['prompt'], 'choices': q['choices'], 'correct_choice_id': key['correct_choice_id'],
                    'feedback': {c: v['feedback'] for c, v in key['choices'].items()},
                    'misconceptions': {c: v['misconception_id'] for c, v in key['choices'].items()},
                    'role': 'retry' if retry else 'required', 'counts_for': PREFIX + key['counts_for'],
                    'source_refs': key.get('source_refs', []), **({'misconception_id': retry_of[qid]} if retry else {})})
            # The course platform names follow-ups <misconception>_followup and _followup_2 (US-40).
            renames = {v: v for v in grading.intro_variant_ids(packet)}
            for m, info in packet['misconceptions'].items():
                if m:
                    renames.update(zip(info['variant_ids'], (f'{m}_followup', f'{m}_followup_2')))
            for original, variant_id in renames.items():
                record = _record(topic['topic_id'], original)
                if not record:
                    continue  # never rendered: students get text feedback and a "Clip unavailable" notice
                script = json.loads((VIDEO / 'scripts' / f"{topic['topic_id']}.{original}.json").read_text(encoding='utf-8'))
                script = copy.deepcopy(script)
                script.update(course_id=DEMO_ID, objective_id=oid, variant_id=variant_id,
                              kind='intro' if variant_id.startswith('intro') else 'followup')
                script['scenes'][0].setdefault('template', script['scenes'][0].get('diagram') or 'biology')
                clips.append((script, {k: record[k] for k in ('video_file', 'captions_file', 'transcript', 'duration_seconds')
                                       if k in record}, label))
                files += [record['video_file'], record['captions_file']]
    return questions, clips, files


def reset(data_dir, reviewer, code=DEFAULT_CODE, teacher_email=None, class_name=DEMO_CLASS_NAME):
    """Remove the demo course (only it) and seed it again, published. Returns what a visitor needs."""
    code = code.upper()
    if not re.fullmatch(f'[{courses.CODE_ALPHABET}]{{6}}', code):
        raise DemoError(f'class codes are 6 characters from {courses.CODE_ALPHABET}')
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise DemoError('name the person who reviewed the sample course (--reviewer); the demo is shown as teacher-reviewed')
    data_dir = Path(data_dir)
    store = courses.CourseStore(data_dir / 'courses.db')
    other = store.course_by_code(code)
    if other and other['course_id'] != DEMO_ID:
        raise DemoError(f'class code {code} belongs to another course ({other["course_id"]}); pick another --code')
    owner = None
    if teacher_email is not None:
        users = accounts.AccountStore(data_dir / 'courses.db', data_dir / 'emails', connection=store.db, lock=store.lock)
        try:
            teacher = users.user_by_email(accounts.normalize_email(teacher_email))
        except ValueError:
            teacher = None
        if not teacher or teacher['role'] != 'teacher' or not teacher['verified_at'] or teacher['deleted_at']:
            store.db.close()
            raise DemoError('--teacher-email must name a verified teacher account; sign up and confirm it first')
        owner = teacher['user_id']
        taken = store.class_by_code(code)
        if taken and taken['class_id'] != DEMO_CLASS_ID:
            store.db.close()
            raise DemoError(f'class code {code} belongs to another class ({taken["name"]}); pick another --code')
    folder = data_dir / 'courses' / DEMO_ID
    with store.lock, store.db:
        for table in TABLES:
            store.db.execute(f'DELETE FROM {table} WHERE course_id = ?', (DEMO_ID,))
        store.db.execute('INSERT INTO courses (course_id,title,join_code,created_at) VALUES (?,?,?,?)',
                         (DEMO_ID, DEMO_TITLE, code, courses.now()))
        if owner:
            # Keep the class row (and so its students) across resets; only its owner, name and code are refreshed.
            store.db.execute('INSERT INTO classes (class_id,owner_id,name,join_code,created_at) VALUES (?,?,?,?,?) '
                             'ON CONFLICT(class_id) DO UPDATE SET owner_id=excluded.owner_id, name=excluded.name, '
                             'join_code=excluded.join_code', (DEMO_CLASS_ID, owner, class_name, code, courses.now()))
            store.db.execute('UPDATE courses SET owner_id=?, class_id=?, unit_order=0 WHERE course_id=?',
                             (owner, DEMO_CLASS_ID, DEMO_ID))
    shutil.rmtree(folder, ignore_errors=True)
    questions, clips, files = lessons()
    # Member A's versioned layout: media for a version lives in media/<version_id>/ and each clip record lists the
    # SHA-256 of its files, which approval checks before the version can go live.
    version_id = str(uuid.uuid4())
    media_dir = folder / 'media' / version_id
    media_dir.mkdir(parents=True)
    for name in files:
        shutil.copyfile(VIDEO / 'media' / name, media_dir / name)
    for _, record, _ in clips:
        record.update(version_id=version_id, media_dir=version_id,
                      media_hashes={n: courses.file_sha256(media_dir / n)
                                    for n in (record['video_file'], record['captions_file'])})
    store.set_draft(DEMO_ID, questions, clips, version=1, version_id=version_id,
                    metadata={'source': 'demo.py: rendered biology clips, no provider calls'})
    store.publish_draft(DEMO_ID, reviewer, CHECKS, store.draft(DEMO_ID)['manifest_hash'],
                        corrections='Seeded showcase sample course (no provider calls).')
    store.db.close()
    out = {'course_id': DEMO_ID, 'join_code': code, 'class_path': f'/class.html#{code}',
           'objectives': len({q['objective_id'] for q in questions}), 'questions': len(questions), 'clips': len(clips)}
    if owner:
        out.update(class_id=DEMO_CLASS_ID, class_code=code, class_path=f'/app.html#/join/{code}')
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    r = sub.add_parser('reset', help='remove and re-seed only the demo course')
    r.add_argument('--data', required=True, help='the CLIPCADEMY_DATA folder the demo server uses (use a demo-only one)')
    r.add_argument('--reviewer', required=True, help='who reviewed the sample course content')
    r.add_argument('--code', default=DEFAULT_CODE, help=f'class code (default {DEFAULT_CODE})')
    r.add_argument('--teacher-email', help='put the demo in a class owned by this verified teacher (React app)')
    r.add_argument('--class-name', default=DEMO_CLASS_NAME, help='name of that class')
    args = parser.parse_args(argv)
    try:
        out = reset(args.data, args.reviewer, args.code, args.teacher_email, args.class_name)
    except DemoError as e:
        print(f'demo reset failed: {e}', file=sys.stderr)
        return 1
    print(f"Demo class {out['join_code']} ready: {out['objectives']} topics, {out['questions']} questions, "
          f"{out['clips']} clips. Students open {out['class_path']}"
          + (" after signing in with the verified account email." if 'class_id' in out else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())

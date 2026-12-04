"""Attach unowned legacy courses to a verified teacher's class."""

import argparse
import json
import secrets
import sqlite3
import uuid
from pathlib import Path

from accounts import AccountStore
from courses import CODE_ALPHABET, CourseStore, now


def migrate(store, accounts, email, name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        raise ValueError('class name must contain 1 to 120 characters')
    name = name.strip()
    with store.lock, store.db:
        teacher = accounts.user_by_email(email)
        if not teacher or teacher['role'] != 'teacher' or not teacher['verified_at']:
            raise ValueError('select a verified teacher account')
        owner = teacher['user_id']
        store.db.execute('CREATE TABLE IF NOT EXISTS legacy_class_imports ('
                         'owner_id TEXT NOT NULL, name TEXT NOT NULL, class_id TEXT NOT NULL, '
                         'PRIMARY KEY(owner_id,name))')
        previous = store.db.execute('SELECT class_id FROM legacy_class_imports WHERE owner_id=? AND name=?',
                                    (owner, name)).fetchone()
        legacy = store.db.execute('SELECT course_id FROM courses WHERE owner_id IS NULL AND class_id IS NULL '
                                  'ORDER BY created_at,course_id').fetchall()
        if not legacy:
            return {'class_id': previous['class_id'] if previous else None, 'migrated': 0}
        class_id = previous['class_id'] if previous else str(uuid.uuid4())
        if not previous:
            for _ in range(20):
                code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
                try:
                    store.db.execute('INSERT INTO classes VALUES (?,?,?,?,?)', (class_id, owner, name, code, now()))
                    break
                except sqlite3.IntegrityError:
                    continue
            else:
                raise RuntimeError('could not allocate a class join code')
            store.db.execute('INSERT INTO legacy_class_imports VALUES (?,?,?)', (owner, name, class_id))
        start = store.db.execute('SELECT COALESCE(MAX(unit_order),-1)+1 FROM courses WHERE class_id=?',
                                 (class_id,)).fetchone()[0]
        store.db.executemany('UPDATE courses SET owner_id=?,class_id=?,unit_order=? WHERE course_id=?',
                             ((owner, class_id, order, row['course_id']) for order, row in enumerate(legacy, start)))
        return {'class_id': class_id, 'migrated': len(legacy)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, help='path to an existing courses.db')
    parser.add_argument('--teacher-email', required=True)
    parser.add_argument('--class-name', required=True)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error('the database does not exist')
    store = CourseStore(args.database)
    try:
        accounts = AccountStore(args.database, connection=store.db, lock=store.lock)
        print(json.dumps(migrate(store, accounts, args.teacher_email, args.class_name)))
    except ValueError as error:
        parser.error(str(error))
    finally:
        store.db.close()


if __name__ == '__main__':
    main()

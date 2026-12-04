"""B4: back up and restore a ClipCademy data folder (databases and course media) together, as one snapshot.

    python3 learning/backup.py backup  --data /data --out /backups/clipcademy-2026-12-01.tar.gz
    python3 learning/backup.py restore --archive /backups/clipcademy-2026-12-01.tar.gz --data /restore-target
    python3 learning/backup.py verify  --data /restore-target

Databases are copied with SQLite's online backup API, so a backup is consistent while the server is running. Restore
refuses to write into a non-empty folder: restore into a fresh folder, verify it, stop the server, then point
CLIPCADEMY_DATA at it (see planning/RELEASE_RUNBOOK.md). App code, database schema and media go back together.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
import tarfile
import tempfile
import time
from pathlib import Path

DATABASES = ('courses.db', 'study.db')
MANIFEST = 'backup-manifest.json'


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def backup(data_dir, out):
    data_dir, out = Path(data_dir), Path(out)
    if not data_dir.is_dir():
        raise SystemExit(f'no data folder at {data_dir}')
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='clipcademy-backup-') as tmp:
        tmp = Path(tmp)
        files = {}
        for name in DATABASES:
            if (data_dir / name).is_file():
                src, dst = sqlite3.connect(str(data_dir / name)), sqlite3.connect(str(tmp / name))
                with dst:
                    src.backup(dst)
                src.close()
                dst.close()
                files[name] = _sha256(tmp / name)
        with tarfile.open(out, 'w:gz') as tar:
            for name in files:
                tar.add(tmp / name, arcname=name)
            courses = data_dir / 'courses'
            if courses.is_dir():
                for path in sorted(p for p in courses.rglob('*') if p.is_file()):
                    rel = path.relative_to(data_dir).as_posix()
                    files[rel] = _sha256(path)
                    tar.add(path, arcname=rel)
            manifest = tmp / MANIFEST
            manifest.write_text(json.dumps({'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                            'files': files}, indent=1), encoding='utf-8')
            tar.add(manifest, arcname=MANIFEST)
    return {'archive': str(out), 'files': len(files)}


def restore(archive, data_dir):
    data_dir = Path(data_dir)
    if data_dir.exists() and any(data_dir.iterdir()):
        raise SystemExit(f'{data_dir} is not empty; restore into a new folder, verify it, then switch CLIPCADEMY_DATA')
    data_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:gz') as tar:
        tar.extractall(data_dir, filter='data')  # 'data' refuses absolute paths, links out, and '..'
    return verify(data_dir)


def verify(data_dir):
    """Every file in the manifest is present with its hash, and each database passes SQLite's integrity check."""
    data_dir = Path(data_dir)
    manifest = json.loads((data_dir / MANIFEST).read_text(encoding='utf-8'))
    problems = [rel for rel, digest in manifest['files'].items()
                if not (data_dir / rel).is_file() or _sha256(data_dir / rel) != digest]
    for name in DATABASES:
        if (data_dir / name).is_file():
            db = sqlite3.connect(str(data_dir / name))
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                problems.append(f'{name}: integrity check failed')
            db.close()
    return {'ok': not problems, 'files': len(manifest['files']), 'problems': problems,
            'backup_created_at': manifest['created_at']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('backup')
    b.add_argument('--data', required=True)
    b.add_argument('--out', required=True)
    r = sub.add_parser('restore')
    r.add_argument('--archive', required=True)
    r.add_argument('--data', required=True)
    v = sub.add_parser('verify')
    v.add_argument('--data', required=True)
    args = parser.parse_args(argv)
    if args.command == 'backup':
        result = backup(args.data, args.out)
    elif args.command == 'restore':
        result = restore(args.archive, args.data)
    else:
        result = verify(args.data)
    print(json.dumps(result, indent=1))
    return 0 if result.get('ok', True) else 1


if __name__ == '__main__':
    sys.exit(main())

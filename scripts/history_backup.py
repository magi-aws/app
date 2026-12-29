"""Offline backup/restore. Stop both services. Use PG* settings for a dedicated database."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess

import psycopg

from import_sqlite import TABLES, fingerprint


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory(root):
    if not root.is_dir() or root.is_symlink():
        raise ValueError('Missing code-versions directory')
    files = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Unexpected symlink')
        if path.is_file():
            files[str(path.relative_to(root))] = digest(path)
    return files


def database(db, root):
    for identifier, payload in db.execute('SELECT id,payload FROM magi_app.assistant_conversations'):
        state = json.loads(payload)
        head = state.get('code_head')
        legacy = 'code_head' not in state and (state.get('last_run') or {}).get('status') == 'SUCCEEDED'
        if head or legacy:
            if not re.fullmatch('[0-9a-f]{32}', identifier) or not (root / identifier / '.git').is_dir():
                raise ValueError('History missing')
            if head and not re.fullmatch('[0-9a-f]{40}', head):
                raise ValueError('Invalid commit')
            subprocess.run(['git', '-C', root / identifier, 'merge-base', '--is-ancestor', head or 'HEAD', 'HEAD'],
                           check=True, stderr=subprocess.DEVNULL)
    tables = {table: list(fingerprint(db.execute(f'SELECT {columns} FROM {table} ORDER BY 1,2')))
              for table, columns in TABLES.items()}
    tables['magi_engine.engine_schema'] = list(fingerprint(
        db.execute('SELECT version FROM magi_engine.engine_schema ORDER BY version')))
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['backup', 'restore'])
    parser.add_argument('bundle', type=Path)
    args = parser.parse_args()
    root = Path(os.environ['IAC_VERSION_DIRECTORY']).resolve()
    bundle = args.bundle.resolve()
    if bundle.is_relative_to(root) or root.is_relative_to(bundle) or not os.environ.get('PGDATABASE'):
        parser.error('Specify separate directories and PGDATABASE.')
    manifest, dump, git = bundle / 'manifest.json', bundle / 'db.dump', bundle / 'code-versions'
    os.umask(0o077)
    with psycopg.connect('') as db:
        if db.info.server_version // 10000 != 17:
            raise ValueError('PostgreSQL 17 required')
        if args.action == 'backup':
            bundle.mkdir()
            db.execute("SET LOCAL lock_timeout='5s'")
            db.execute('LOCK TABLE ' + ','.join(TABLES) + ' IN SHARE MODE')
            tables = database(db, root)
            files = inventory(root)
            subprocess.run(['pg_dump', '-Fc', '--no-owner', '--no-acl', '-f', dump], check=True, stderr=subprocess.DEVNULL)
            shutil.copytree(root, git, symlinks=True)
            if inventory(git) != files or inventory(root) != files:
                raise ValueError('History changed during backup')
            manifest.write_text(json.dumps(dict(tables=tables, files=files, dump=digest(dump)), indent=2))
        else:
            saved = json.loads(manifest.read_text())
            if root.exists() or db.execute("SELECT 1 FROM pg_namespace WHERE nspname IN ('magi_app','magi_engine')").fetchone():
                raise ValueError('Restore requires fresh database and absent history directory')
            if digest(dump) != saved['dump'] or inventory(git) != saved['files']:
                raise ValueError('Backup checksum mismatch')
            subprocess.run(['pg_restore', '-1', '--no-owner', '--no-acl', '-d', db.info.dbname, dump], check=True, stderr=subprocess.DEVNULL)
            tables = database(db, git)
            if tables != saved['tables']:
                raise ValueError('Restored table counts or hashes differ')
            shutil.copytree(git, root)
            files = inventory(root)
            if files != saved['files']:
                raise ValueError('Restored Git hashes differ')
        print(args.action, len(tables), 'tables,', len(files), 'Git files verified')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, psycopg.Error, subprocess.SubprocessError):
        raise SystemExit('Backup or verification failed. Check database, Git history and bundle integrity.') from None

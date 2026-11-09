"""Consistent local SQLite backups, including WAL writes, never overwriting."""
import hashlib
import sqlite3
from pathlib import Path
from uuid import uuid4
from .store import connect


def backup_database(destination: Path):
    target=destination.resolve()
    if target.exists():raise ValueError('backup_destination_already_exists')
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_name(target.name+'.'+uuid4().hex+'.tmp')
    try:
        with connect() as source:
            output=sqlite3.connect(temporary)
            try:
                source.backup(output)
                if output.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                    raise RuntimeError('backup_integrity_failed')
            finally:
                output.close()
        temporary.rename(target)
    finally:
        if temporary.exists():temporary.unlink()
    return {'path':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'integrity':'ok'}

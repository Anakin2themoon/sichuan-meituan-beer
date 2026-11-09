"""Atomic parent-table upgrade preserving existing evidence and child links."""
import sqlite3
from pathlib import Path
from uuid import uuid4
from .settings import ROOT


def upgrade_native_context(db):
    columns=list(db.execute('PRAGMA table_info(flash_city_contexts)'))
    main=next(c for c in columns if c['name']=='main_evidence_id')
    if not main['notnull']:return
    expected=['id','city_code','location_label','device_id','main_evidence_id','flash_evidence_id','observed_at','region_basis','delivery_verified']
    if [c['name'] for c in columns]!=expected or db.in_transaction:raise RuntimeError('native_context_migration_precondition_failed')
    if list(db.execute('PRAGMA foreign_key_check')):raise RuntimeError('native_context_existing_foreign_key_error')
    count=db.execute('SELECT COUNT(*) FROM flash_city_contexts').fetchone()[0]
    if count:
        filename=next(r['file'] for r in db.execute('PRAGMA database_list') if r['name']=='main')
        if not filename:raise RuntimeError('native_context_persistent_backup_required')
        target=Path(filename).parent/'backups'/('before-native-context-'+uuid4().hex+'.db')
        target.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(target) as backup:
            db.backup(backup)
            if backup.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('native_context_backup_integrity_failed')
    db.execute('PRAGMA foreign_keys=OFF')
    try:
        db.execute('BEGIN IMMEDIATE')
        original=[tuple(r) for r in db.execute('SELECT * FROM flash_city_contexts ORDER BY id')]
        tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        children=[t for t in tables if any(r['table']=='flash_city_contexts' for r in db.execute('PRAGMA foreign_key_list("'+t.replace('"','""')+'")'))]
        counts={t:db.execute('SELECT COUNT(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t in children}
        script=(ROOT/'db/020_native_food_flash_contexts.sql').read_text(encoding='utf-8')
        for statement in script.split(';'):
            if statement.strip():db.execute(statement)
        if original!=[tuple(r) for r in db.execute('SELECT * FROM flash_city_contexts ORDER BY id')]:raise RuntimeError('native_context_rows_changed')
        if any(db.execute('SELECT COUNT(*) FROM "'+t.replace('"','""')+'"').fetchone()[0]!=n for t,n in counts.items()):raise RuntimeError('native_context_child_rows_changed')
        if list(db.execute('PRAGMA foreign_key_check')):raise RuntimeError('native_context_foreign_key_check_failed')
        db.commit()
    except BaseException:
        db.rollback();raise
    finally:db.execute('PRAGMA foreign_keys=ON')

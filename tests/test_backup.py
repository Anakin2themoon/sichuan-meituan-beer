import sqlite3
import pytest
from beer_system.backup import backup_database
from beer_system.store import seed_demo


def test_consistent_backup_preserves_data_and_never_overwrites(tmp_path):
    seed_demo();target=tmp_path/'backup.db'
    result=backup_database(target)
    assert result['integrity']=='ok' and len(result['sha256'])==64
    with sqlite3.connect(target) as db:
        assert db.execute('SELECT count(*) FROM prices').fetchone()[0]==5
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    with pytest.raises(ValueError,match='already_exists'):backup_database(target)

"""Exercise the real profile storage and backup merge, without provider traffic."""
from companion.storage import Storage
from companion.services import backup
from companion.services.market_personal import mutate, read_records

CAT = {'groups': [{'id': 100, 'name': 'Potion', 'category': 'medicine', 'records': [{'id': 100}]}]}

def test_local_market_records_real_storage_and_backup(tmp_path):
    a = Storage(tmp_path / 'a.sqlite3', tmp_path / 'backup-a')
    b = Storage(tmp_path / 'b.sqlite3', tmp_path / 'backup-b')
    try:
        mutate(a, CAT, {'action':'watch','item_id':100})
        mutate(a, CAT, {'action':'save','item_id':100,'quantity':2,'unit_cost':500})
        before = read_records(a, CAT)
        payload = backup.export_all(a)
        backup.import_all(b, payload, 'replace')
        assert read_records(b, CAT) == before
        backup.import_all(b, payload, 'merge')
        assert read_records(b, CAT) == before
        record = before['holdings'][0]
        mutate(b, CAT, {'action':'save','id':record['id'],'item_id':100,'quantity':3,'unit_cost':500})
        # An older copy must not create another acquisition lot or undo the edit.
        backup.import_all(b, payload, 'merge')
        assert len(read_records(b, CAT)['holdings']) == 1
        assert read_records(b, CAT)['holdings'][0]['quantity'] == 3
        b.close()
        b = Storage(tmp_path / 'b.sqlite3', tmp_path / 'backup-b')
        assert read_records(b, CAT)['holdings'][0]['quantity'] == 3
    finally:
        a.close()
        b.close()

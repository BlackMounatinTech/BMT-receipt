"""Shared calling cursor only; never logs a dial or changes a lead."""
import crm_calling
import crm_store as store


def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_call_sync (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
        list_id TEXT NOT NULL, lead_id INTEGER)''')
    con.execute("INSERT OR IGNORE INTO crm_call_sync VALUES(1,0,'',NULL)")


def read():
    with store.connect() as con:
        schema(con)
        return dict(con.execute('SELECT revision,list_id,lead_id FROM crm_call_sync WHERE id=1').fetchone())


def select(payload):
    if not isinstance(payload, dict):
        raise ValueError('Provide the calling selection.')
    revision, list_id, lead_id = (payload.get(k) for k in ('revision','list_id','lead_id'))
    if type(revision) is not int or revision < 0 or not isinstance(list_id,str) or len(list_id)>200:
        raise ValueError('Refresh the calling session before changing leads.')
    if type(lead_id) is not int or lead_id <= 0:
        raise ValueError('Choose a lead to share.')
    if not any(row['id']==lead_id for row in crm_calling.items(list_id)):
        raise ValueError('That company is no longer in this calling list. Refresh first.')
    with store.connect() as con:
        schema(con)
        con.commit()
        con.execute('BEGIN IMMEDIATE')
        result = con.execute('UPDATE crm_call_sync SET revision=revision+1,list_id=?,lead_id=? WHERE id=1 AND revision=?',
                             (list_id,lead_id,revision))
        if result.rowcount!=1:
            raise store.Conflict('The other device changed leads. Refresh before continuing.')
        return dict(con.execute('SELECT revision,list_id,lead_id FROM crm_call_sync WHERE id=1').fetchone())

"""SQLite write-ahead persistence for the MES/WMS ledger and physical outbox."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))


class DurableWalJournal:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        with self.transaction() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS checkpoints (
                stream TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS dispatch_intents (
                message_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, robot_id TEXT NOT NULL,
                payload TEXT NOT NULL, state TEXT NOT NULL CHECK (state IN
                ('PENDING_SEND', 'SENT', 'ACKED', 'ARRIVED_COMMITTED', 'ABORTED')),
                acknowledgement TEXT)''')

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            if db.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
                raise RuntimeError('The journal requires SQLite WAL mode')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def read(db, stream):
        row = db.execute('SELECT revision,payload FROM checkpoints WHERE stream=?', (stream,)).fetchone()
        return (row['revision'], json.loads(row['payload'])) if row else (0, None)

    @staticmethod
    def write(db, stream, revision, payload):
        body = canonical_json(payload)
        if revision == 0:
            cursor = db.execute('INSERT OR IGNORE INTO checkpoints VALUES (?,1,?)', (stream, body))
        else:
            cursor = db.execute('UPDATE checkpoints SET revision=revision+1,payload=? WHERE stream=? AND revision=?',
                                (body, stream, revision))
        if cursor.rowcount != 1:
            raise RuntimeError(f'{stream} writer is stale. Reopen and reconcile the journal.')
        return revision + 1

    @staticmethod
    def enqueue(db, command):
        db.execute('INSERT INTO dispatch_intents VALUES (?,?,?,?,?,NULL)',
                   (command['message_id'], command['order_id'], command['vda5050']['serialNumber'],
                    canonical_json(command), 'PENDING_SEND'))

    @staticmethod
    def dispatch(db, message_id):
        row = db.execute('SELECT * FROM dispatch_intents WHERE message_id=?', (message_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown dispatch message_id')
        return dict(row)

    @staticmethod
    def non_terminal_dispatches(db):
        rows = db.execute(
            "SELECT * FROM dispatch_intents WHERE state IN ('PENDING_SEND', 'SENT', 'ACKED') ORDER BY rowid"
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def transition(db, message_id, expected, state, acknowledgement=None):
        cursor = db.execute('''UPDATE dispatch_intents SET state=?,acknowledgement=COALESCE(?,acknowledgement)
                               WHERE message_id=? AND state=?''',
                            (state, None if acknowledgement is None else canonical_json(acknowledgement),
                             message_id, expected))
        if cursor.rowcount != 1:
            raise RuntimeError(f'Dispatch transition requires {expected}')

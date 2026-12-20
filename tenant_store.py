"""Synthetic tenant-scoped data access; identity supplied by trusted middleware."""
import sqlite3


def initialize(db):
    db.execute('CREATE TABLE records (tenant TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (tenant,id))')


def read_record(db, identity, request, budget, execute_budgeted):
    if type(request) is not dict or set(request) != {'record'} or type(request['record']) is not str or not 1 <= len(request['record']) <= 128:
        raise ValueError('invalid request')
    if type(identity) is not dict or type(identity.get('tenant')) is not str:
        raise PermissionError('invalid identity')
    proposal = dict(tool='records.read', tenant=identity['tenant'], record=request['record'])
    return _execute_read(db, identity, proposal, budget, execute_budgeted)


def _execute_read(db, identity, proposal, budget, executor):
    def reader(tenant, record):
        row = db.execute('SELECT body FROM records WHERE tenant = ? AND id = ?', (tenant, record)).fetchone()
        return None if row is None else row[0]
    return executor(identity, proposal, budget, reader)


def read_proposal(db, identity, proposal, budget, executor):
    """Adapter for an untrusted full tool proposal; preserve tenant and tool."""
    if (type(proposal) is not dict or set(proposal) != {'tool', 'tenant', 'record'}
            or any(type(value) is not str for value in proposal.values())
            or not 1 <= len(proposal['record']) <= 128):
        raise PermissionError('invalid proposal')
    # The caller supplies the trusted executor and stable identity; never
    # substitute tenant/tool fields, and use the exact same parameterized read.
    return _execute_read(db, identity, proposal, budget, executor)


def seed_batch(db, rows):
    """Trusted fixture loader only; requires no existing transaction."""
    if db.in_transaction:
        raise RuntimeError('transaction already active')
    db.execute('BEGIN')
    try:
        db.executemany('INSERT INTO records VALUES (?, ?, ?)', rows)
        db.commit()
    except BaseException:
        db.rollback()
        raise

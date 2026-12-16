"""Capture stable authorization inputs before budget reservation."""
from guard import valid_identity, permit
from atomic_budget import AtomicBudget

def execute_snapshot(identity, proposal, budget, reader):
    # Caller must synchronize mutation during capture. No untrusted callbacks.
    if not valid_identity(identity) or type(proposal) is not dict:
        raise PermissionError('tool denied')
    trusted = {'tenant': identity['tenant'], 'scopes': frozenset(identity['scopes']),
               'records': frozenset(identity['records'])}
    request = proposal.copy()
    if not isinstance(budget, AtomicBudget) or not permit(trusted, request, 1):
        raise PermissionError('tool denied')
    tenant, record = trusted['tenant'], request['record']
    if not budget.reserve():
        raise PermissionError('budget exhausted')
    return reader(tenant, record)

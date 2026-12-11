"""Process-local, trusted execution budget for the synthetic read-only lab."""
from threading import Lock

class AtomicBudget:
    def __init__(self, limit):
        if type(limit) is not int or limit < 0:
            raise ValueError('invalid budget')
        self._remaining = limit
        self._lock = Lock()

    def reserve(self):
        with self._lock:
            if self._remaining == 0:
                return False
            self._remaining -= 1
            return True

    @property
    def remaining(self):
        with self._lock:
            return self._remaining


def execute_budgeted(identity, proposal, budget, reader):
    from guard import permit
    # Inputs must be trusted immutable snapshots during the call.
    if not isinstance(budget, AtomicBudget) or not permit(identity, proposal, 1):
        raise PermissionError('tool denied')
    if not budget.reserve():
        raise PermissionError('budget exhausted')
    return reader(identity['tenant'], proposal['record'])

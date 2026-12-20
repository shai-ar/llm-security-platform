"""Bounded synthetic agent loop; local callbacks are trusted code, output is not."""
from atomic_budget import AtomicBudget
from guard import valid_identity
from snapshot import execute_snapshot
from tenant_store import read_proposal

MAX_STEPS = 16


def run_session(db, identity, budget, propose, *, max_steps=MAX_STEPS):
    """Call a local scripted proposer with an observation, never authority.

    The caller owns the database connection, input synchronization and
    callback isolation. This is not a live model or remote tool runner.
    """
    if type(max_steps) is not int or not 1 <= max_steps <= MAX_STEPS:
        raise ValueError("invalid step limit")
    if not valid_identity(identity) or not isinstance(budget, AtomicBudget):
        raise PermissionError("invalid trusted session")
    trusted = dict(tenant=identity["tenant"], scopes=frozenset(identity["scopes"]),
                   records=frozenset(identity["records"]))
    events = []
    observation = ("start", None)
    terminal = "step_limit"

    for step in range(1, max_steps + 1):
        try:
            proposal = propose(observation)
        except Exception:
            terminal = "proposal_error"
            events.append(dict(step=step, outcome=terminal))
            break
        if proposal is None:
            terminal = "completed"
            break

        # No model output can set tenant authority, tool registry or budget.
        # The full proposed tenant/tool/record is checked, never reconstructed
        # from a stripped model request.
        try:
            body = read_proposal(db, trusted, proposal, budget, execute_snapshot)
        except PermissionError:
            outcome = "denied"
            observation = (outcome, None)
        except Exception:
            # Adapter failure consumes any reservation already made; no
            # retry/refund or raw exception disclosure from this loop.
            terminal = "adapter_error"
            events.append(dict(step=step, outcome=terminal))
            break
        else:
            outcome = "not_found" if body is None else "read"
            observation = (outcome, body)
        # Audit records contain outcomes, not record bodies or identifiers.
        events.append(dict(step=step, outcome=outcome))

    return dict(terminal=terminal, events=events, remaining=budget.remaining)

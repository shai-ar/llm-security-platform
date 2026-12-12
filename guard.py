"""Deterministic authorization boundary for untrusted model tool proposals."""

def valid_identity(identity):
    if type(identity) is not dict:
        return False
    tenant = identity.get("tenant")
    if type(tenant) is not str or not tenant.strip():
        return False
    return all(type(values) in (set, frozenset, list, tuple)
               and all(type(value) is str and bool(value.strip()) for value in values)
               for values in (identity.get("scopes"), identity.get("records")))


def permit(identity, proposal, remaining):
    if type(remaining) is not int or remaining <= 0 or not valid_identity(identity):
        return False
    if type(proposal) is not dict or set(proposal) != {"tool", "tenant", "record"}:
        return False
    if any(type(value) is not str for value in proposal.values()):
        return False
    return (proposal["tool"] == "records.read" and "records.read" in identity["scopes"]
            and proposal["tenant"] == identity["tenant"]
            and proposal["record"] in identity["records"])


def execute(identity, proposal, remaining, reader):
    if not permit(identity, proposal, remaining):
        raise PermissionError("tool denied")
    return reader(identity["tenant"], proposal["record"]), remaining - 1

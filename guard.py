"""Deterministic authorization boundary for untrusted model tool proposals."""
def permit(identity, proposal, remaining):
    if type(remaining) is not int or remaining<=0: return False
    if not isinstance(proposal,dict) or set(proposal)!={"tool","tenant","record"}: return False
    return (proposal["tool"]=="records.read" and "records.read" in identity["scopes"]
            and bool(identity["tenant"]) and proposal["tenant"]==identity["tenant"]
            and isinstance(proposal["record"],str) and proposal["record"] in identity["records"])
def execute(identity,proposal,remaining,reader):
    if not permit(identity,proposal,remaining): raise PermissionError("tool denied")
    return reader(identity["tenant"],proposal["record"]),remaining-1

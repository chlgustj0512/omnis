"""Optional Korean display names for an already verified two-axis role index.
No edits, metadata writes, alternate target coordinates or new permission paths.
"""
import re

SUFFIX = "견적"


def recognize(original, request, meta, index):
    baseline = original(request, meta, index)
    roles = meta["roles"]
    if len(roles) < 2 or set(roles) != set(index):
        return baseline
    names = [role.split("::")[-1] for role in roles]
    labels = [name.removesuffix(SUFFIX) for name in names]
    if any(not n.endswith(SUFFIX) for n in names) or len(set(labels)) != len(roles):
        return baseline
    reserved = set(meta["axes"]) | set(meta["names"]) | set(names)
    reserved.update(entry.split("::")[-1] for calls in index.values() for entry in calls)
    if any(not re.fullmatch("[가-힣]{2,}", label) or label in reserved for label in labels):
        return baseline
    # Extend only the set of words matched by the existing boundary check.
    # Nothing is added to the call graph or to the list sent to the model.
    terms = {role: [*index[role], label] for role, label in zip(roles, labels, strict=True)}
    found, quantities = original(request, meta, terms)
    if quantities != baseline[1]:
        raise ValueError("changed quantity evidence")
    # Preserve all competing terms. The original parser requires a unique
    # target at the beginning of the request and rejects conflicting evidence.
    return found, quantities

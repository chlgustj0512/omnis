"""Resolve a registered name ending in 쪽 before the optional 쪽은 suffix.
A shorter registered interpretation always prevents automatic selection."""
from pathlib import Path


def split(particle,signals,q,meta,index):
    prefix=particle.match(q)
    if not prefix or prefix[2]!="쪽은":
        return prefix
    original,_=signals(q,meta,index)
    full=prefix[1]+"쪽"
    if [w for role in original for w in role]!=[full]:
        return prefix
    shorter,_=signals(prefix[1]+"은"+q[prefix.end():],meta,index)
    # With both readings the old parser sees original evidence alongside
    # the proposed suffix rewrite and refuses to build a change.
    return prefix if any(shorter) else None


def files(assembler,dest):
    data=assembler.files(dest)
    text=data["omnis_anchors.py"].decode("utf8")
    anchor="    prefix=PARTICLE.match(q)"
    if text.count(anchor)!=1 or text.count("if any(original):\n            return None")!=1:
        raise ValueError("E_PREFIX_VERSION")
    text=text.replace(anchor,"    from role_boundary import split\n    prefix=split(PARTICLE,core.signals,q,meta,index)")
    data["omnis_anchors.py"]=text.encode("utf8")
    data["role_boundary.py"]=Path(__file__).read_bytes()
    return data

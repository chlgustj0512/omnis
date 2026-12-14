"""Stage the registered-name parser for the CLI and the measured editor."""
from pathlib import Path


def files(legacy,boundary,dest):
    data=boundary.files(legacy,dest)
    original=data["omnis_anchors.py"].decode("utf8")
    old='''        targets,_=core.signals(q,meta,index)
        return core.ask("ask-basis" if sum(bool(x) for x in targets)==1 else "ask-target")'''
    new='''        targets,_=core.signals(q,meta,index)
        prefix=PARTICLE.match(q)
        if prefix and prefix[2]=="쪽은" and any(prefix[1]+"쪽" in t for t in targets):
            short,_=core.signals(prefix[1]+"은"+q[prefix.end():],meta,index)
            if any(short):
                return core.ask("ask-target")
        return core.ask("ask-basis" if sum(bool(x) for x in targets)==1 else "ask-target")'''
    if original.count(old)!=1:
        raise ValueError("E_PARTICLE_READER")
    data["omnis_anchors.py"]=original.replace(old,new).encode("utf8")
    return data


def stage(legacy,boundary,dest):
    dest.mkdir(parents=True,exist_ok=True)
    for name,blob in files(legacy,boundary,dest).items():
        p=dest/name
        if p.exists():
            if p.read_bytes()!=blob:
                raise ValueError("E_VERSION")
        else:
            p.write_bytes(blob)

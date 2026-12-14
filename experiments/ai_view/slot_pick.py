"""Transient key and integer-only suggestion for a fixed, trusted list of calls."""
from dataclasses import dataclass
import json
from launch_edit import check,parse,digest

def grouped(rows):
    check(type(rows) is list and rows and all(type(x) is dict and x.keys()==rows[0].keys() for x in rows))
    common={k:v for k,v in rows[0].items() if all(type(r[k]) is type(v) and r[k]==v for r in rows)}
    rest=[{k:v for k,v in r.items() if k not in common} for r in rows]
    check([{**common,**r} for r in rest]==rows)
    return {"공통":common,"호출별":rest}

@dataclass(frozen=True)
class Panel:
    keys:tuple
    key:str

    def propose(self,*,key,reply):
        check(type(key) is str and self.key==key and type(reply) is str)
        data=parse(reply)
        check(type(data) is dict and set(data)=={"pick"})
        n=data["pick"]
        check(type(n) is int and 0<=n<=len(self.keys))
        return n

def panel(views):
    check(type(views) is tuple and len(views)>=2)
    one=views[0]
    check(len(views)==len(one.rows))
    for k,v in enumerate(views,1):
        check(v.selection.slot==k and v.rows==one.rows)
        check((v.origin,v.package,v.capture,v.image,v.target,v.formal,v.old,v.new)==
              (one.origin,one.package,one.capture,one.image,one.target,one.formal,one.old,one.new))
        v.preview()
    keys=tuple(v.key for v in views)
    return Panel(keys,digest(json.dumps(["omnis-slot-menu/1",keys],separators=(",",":")).encode()))

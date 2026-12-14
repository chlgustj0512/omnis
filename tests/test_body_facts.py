"""Call the Omnis policy directly. These tests exercise formal inputs, not executable files."""
from test_requirements import EXE,BEFORE,checked,save,sys,digest,json
from test_body_evidence import FAMILIES,OPS
from hashlib import sha256
def fact(name,typ=False,detail="",width=0):
    return '본문규격::본문단서(isType:%s,name:"%s",detail:"%s",widthKey:%d)'%(
            "참"if typ else"거짓",name,detail,width)
def run():
    image=EXE.parent/"profile.obc"
    count=0;h=sha256()
    def probe(items,fail=False,**values):
        nonlocal count
        args=["run",image,"본문규격::요구기능","--arg","["+",".join(items)+"]"]
        fields="fixedAt bitsAt tasksAt scope scopeAt replaceAt arrayAt readAt buildAt".split()
        assert set(values)<=set(fields)
        expected='실패("E_BODY_PROFILE")'if fail else "성공(본문규격::요구근거("+", ".join(
            x+": "+str(values.get(x,0))for x in fields)+"))"
        for tool in (EXE,BEFORE):
            got=checked(tool,*args).stdout.decode().strip()
            assert got==expected,(items,got,expected)
        count+=1;h.update((args[-1]+expected+"\n").encode())
    probe([])
    for n in range(-65,130):
        probe([fact("machine",True,width=n)],n in (-65,0,129),**({"bitsAt":1}if n>64 else{"fixedAt":1}))
    for i,name in enumerate(FAMILIES[1:],1):
        level={10:1,11:3,12:3,13:3,14:4,15:5,16:5,17:5,18:7}.get(i,0)
        probe([fact(name,True)],tasksAt=int(6<=i<=18),arrayAt=int(i==19),scope=level,scopeAt=int(level>0))
        if i in (15,16):probe([fact(name,True,"record")],tasksAt=1,scope=6,scopeAt=1)
    for name in OPS:
        lvl=3 if name=="channel"or name.startswith("file.")else 2 if name in ("task.cleanup","task.is_cleanup")else int(
            name in ("task.scope","task.issues","task.reason","task.issue_id","task.child_failed"))
        probe([fact(name)],scope=lvl,scopeAt=int(lvl>0),replaceAt=int(name=="list.replace"))
    probe([fact("bad",True)],True);probe([fact("bad")],True)
    probe([fact("array",True,width=1)],True);probe([fact("constant",width=2)],True)
    probe([fact("unary",detail="join"),fact("unary",detail="from_utf8"),fact("binary",detail="byte_at"),
           fact("unary",detail="byte_length")],buildAt=1,readAt=3)
    probe([fact("array",True),fact("array"),fact("task.scope"),fact("task.cleanup"),
           fact("channel.receive_end",True,"record"),fact("file.receiver",True),fact("file.chunk",True),
           fact("file.chunk",True)],arrayAt=1,tasksAt=5,scope=7,scopeAt=7)
    return dict(binary=digest(EXE),before=digest(BEFORE),reader=digest(image),count=count,transcript=h.hexdigest())
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=run();save("facts",r);print("PASS",r)

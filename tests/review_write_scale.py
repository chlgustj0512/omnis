"""Vary the number of identical assignments instead of padding unrelated code."""
from pathlib import Path
import json
import tempfile
from test_build_paths import ROOT,OUT,TOOL,STAGE,FILES,PRIOR,revision,previous,digest,ident,packed,ok,rejected
from review_build_types import Counts,wire
from write_selection import review

def source(w,n):
    tag=f"writes{n}"
    lines=["1 function main","1-1 output integer","1-2 const x value:10",
           "1-3 var score type:integer value:0","1-4 var total type:integer value:0"]
    for i in range(n):
        lines.extend([f"1-{2*i+5} set target:score value:f(x)",f"1-{2*i+6} set target:total value:total+score"])
    lines.extend([f"1-{2*n+5} return total","2 function f","2-1 input v type:integer","2-2 output integer","2-3 return v"])
    return packed(w,tag,"\n".join(lines)+"\n"),tag

def audit():
    counts=Counts()
    report={"toolSha256":{name:digest(STAGE/name) for name in FILES},"prior":digest(PRIOR),"sizes":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);prior=previous(work)
        for n in (1,4,8,16,64,256):
            pkg,tag=source(work,n)
            rev=revision(pkg);index=n//2;site=ident(f"1-{2*index+5}",tag)
            q=["main","input","f","v"]
            into=["--into","score"]
            groups={}
            if n>1:
                invalid=work/"ambiguous.ons"
                rejected("E_MEMBER",TOOL,"edit-members",pkg,rev,invalid,*q,"x","int","25",*into,"--write","set")
                assert not invalid.exists()
            for mode in ("prior","writes","selected","focus"):
                sub=work/(tag+mode);sub.mkdir()
                exe=prior if mode=="prior" else TOOL
                events=[]
                def command(*args):
                    reply=ok(exe,*args).decode().strip()
                    events.append({"args":[exe.name,*[arg.name if isinstance(arg,Path) else arg for arg in args]],"reply":reply})
                    return reply
                if mode=="focus":
                    details=json.loads(command("find-reads",pkg,rev,*q,*into,"--site-id",site,"--writes"))
                    assert details["count"]==1 and details["statement"]==site
                    assert details["matches"][0]["statement"]==site
                elif mode!="selected":
                    choices=json.loads(command("find-reads",pkg,rev,*q,*into,"--list" if mode=="prior" else "--writes"))
                    assert choices["count"]==len(choices["matches"])==n
                    if mode=="writes":
                        assert choices["matches"][index]["statement"]==site
                        assert all(r["write"]=="set" and not r["inLoop"] for r in choices["matches"])
                if mode=="prior":
                    answer=choices if n==1 else json.loads(command("find-reads",pkg,rev,*q,*into,"--choice",str(index)))
                    assert answer["statement"]==site
                    op="reads"
                    args=[site,str(answer["index"]),answer["old"],"int","25"]
                else:
                    op="members"
                    args=[*q,"x","int","25","--write","set","--site-id",site,*into]
                events.append(dict(reviewed=site,revision=rev,scope="statement",value=25))
                dest=sub/"candidate.ons";image=sub/"candidate.obc"
                req=[pkg,rev,dest,*args]
                if mode=="focus":
                    item=review(TOOL,pkg,rev,*q,into="score",scope="statement",value=25,statement=site)
                    bound=item.confirmed(revision=rev,statement=site,scope="statement")
                    assert list(bound.arguments(dest))==req
                stamp=command("edit-"+op,*req)
                assert json.loads(command("verify-"+op,*req))=={"verified":True,"count":1,"revision":stamp}
                command("build",dest,image);command("check",image)
                assert int(command("run",image))==10*n+15
                groups[mode]={"tokens":counts(wire(events)),"events":events,"files":[digest(dest),digest(image)]}
            assert groups["writes"]["events"][1:]==groups["selected"]["events"]
            assert groups["focus"]["events"][1:]==groups["selected"]["events"]
            assert all(g["files"]==groups["selected"]["files"] for g in groups.values())
            report["sizes"][str(n)]={"input":digest(pkg),"modes":groups}
            print(n,[x["tokens"]["o200k_base"] for x in groups.values()],flush=True)
    return report
if __name__=="__main__":
    (OUT/"scale.json").write_text(json.dumps(audit(),ensure_ascii=False,indent=2),encoding="utf8")

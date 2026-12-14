"""Post-hoc sensitivity only. Preserve the pre-registered primary verdicts and total costs."""
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import trial_aim as t

FILE=t.OUT/"scope-check.json"

def check():
    scores=t.read(t.OUT/"scores.json")
    rows=t.lines(t.LOG)
    disputed=[r for r in rows if r["group"]=="open" and r["verdict"]["behavior"] and not r["verdict"]["scope"]]
    assert len(disputed)==2 and {r["arm"] for r in disputed}==set(t.ARMS) and {r["project"] for r in disputed}=={1}
    final=disputed[0]["history"][-1]
    assert all(r["history"][-1]["proof"]==final["proof"] for r in disputed)
    p=t.read(t.PROJECTS)["projects"][1]
    c=t.read(t.SUITE)["cases"][1]
    directory=t.BASE/"1"
    copies={}
    with TemporaryDirectory(dir=t.ROOT/"tmp") as tmp:
        for name in ("saved","alternative"):
            work=Path(tmp)/name
            work.mkdir()
            editor=t.adapter.AimReview(t.EXE,t.LIB,t.WITNESS,directory/"app.ons",p["revision"],
                            directory/"public.examples",p["files"]["public.examples"],work)
            menu=editor.act(dict(tool="list"))["위치"]
            def locate(target):
                return next(x[0] for x in menu if x[1]==target and x[3]==1)
            target="공동조정" if name=="saved" else "개나리::사은품수"
            changes=[dict(site=locate("민들레::사은품수"),old="0",new="4"),dict(site=locate(target),old="0",new="2")]
            if name=="saved":assert all(r["history"][-2]["action"]==dict(tool="edit",changes=changes)for r in disputed)
            proposal=editor.act(dict(tool="edit",changes=changes))
            result=editor.act(dict(tool="apply",candidate=proposal["후보"][0]["candidate"]))
            if name=="saved":assert result["proof"]==final["proof"]
            v=t.judge.grade(editor.engine,editor.destination,p,c)
            assert v["behavior"] and v["scope"]==(name=="alternative")
            def value(fn):
                return editor.engine.run("run",editor.destination,fn)
            copies[name]=dict(proof=result["proof"],behavior=v["observed"],scope=v["scope"],
                              module=value("개나리::사은품수"),offset=value("공동조정"))
            editor.engine.current()
    assert copies["saved"]["behavior"]==copies["alternative"]["behavior"]
    assert (copies["saved"]["module"],copies["alternative"]["module"])==("0","2")
    assert (copies["saved"]["offset"],copies["alternative"]["offset"])==("2","0")
    comparison={}
    for arm in t.ARMS:
        runs=[r for r in rows if r["group"]=="open" and r["arm"]==arm]
        out=comparison[arm]={}
        for mode in ("locked","acceptEquivalent","omitCase2"):
            sample=[r for r in runs if mode!="omitCase2" or r["project"]!=1]
            n=sum(r["verdict"]["complete"] or (mode=="acceptEquivalent" and r in disputed) for r in sample)
            costs={k:sum(Fraction(str(r["stats"][k]))for r in sample) for k in runs[0]["stats"]}
            if mode=="locked":assert n==scores["groups"]["open"]["arms"][arm]["done"]
            out[mode]=dict(n=n,count=len(sample),rate=str(Fraction(n,len(sample))),
                      cost={k:str(v/n)for k,v in costs.items()} if n else None)
    return dict(postHoc=True,case=2,request=c["steps"][0]["request"],copies=copies,
                comparison=comparison,modelCalls=0,log=t.digest(t.LOG))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    if "--record" in sys.argv:t.seal(FILE,doc)
    assert t.read(FILE)==doc
    print(doc["copies"])

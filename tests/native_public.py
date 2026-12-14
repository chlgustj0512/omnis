"""Cross-check native before/after results against the prior runtime and independent ONS mutations."""
import json,sys,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from unittest.mock import patch
import trial_public as t
import native_compare as prior, test_public
import test_scalar,regress_scalar
from test_package import canonical,revision
from trial_public import ROOT,OUT,EXE,read,digest,seal,cli

OLD=t.prev.OUT/"omnis.exe"
EXAMPLES=[ROOT/p for p in ["src/tools/묶음검산.omni","examples/records/두팀점수.omni","examples/tasks/저녁준비.omni",
                            "examples/05-오류-위치.omni"]]
def request(before,after):
    return ["compare-revisions",before,read(before)["revision"],after,read(after)["revision"]]

def run(*args,error=None,rc=0):
    p=subprocess.run([EXE,*map(str,args)],capture_output=True,timeout=40)
    if error:
        assert p.returncode==2 and not p.stdout and (" "+error+":") in p.stderr.decode(),(
            args[:7],error,p.returncode,p.stderr.decode()[:350],p.stdout[:120])
        return
    assert p.returncode==rc and not p.stderr,(args[:7],rc,p.returncode,p.stderr.decode()[:350])
    return json.loads(p.stdout)

def rows_args(rows):
    return [s for fn,args in rows for s in ["--case",fn,*[i for a in args for i in ("--arg",a)]]]

def check():
    failures=Counter()
    def reject(code,*args):
        run(*args,error=code)
        failures[code]+=1
    def sample(file):return [file,read(file)["revision"]]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="입력 예시 ") as tmp:
        w=Path(tmp)
        def pack(src):
            dest=w/(src.stem+".ons")
            cli("pack",dest,src)
            return dest
        program,board,task,zero=map(pack,EXAMPLES)
        base=read(program)
        # Two observed strings inside distinct variants, plus a divisor.
        sites=json.loads(cli("value-sites",program,base["revision"]))["sites"]
        edits=[]
        for before,after in [("대기","재확인"),("범위 밖","입력 오류"),("3","7")]:
            r,=[s for s in sites if s["before"][1]==before]
            edits.extend([r["statement"]["id"],r["at"],r["kind"],before,after])
        ticket=json.loads(cli("plan-value",program,base["revision"],*edits))
        target=w/"다른 이름.ons"
        edit=program,base["revision"],target,ticket["ticket"],*edits
        cli("edit-value",*edit);cli("verify-value",*edit)
        cases=[("검산::판독",[x,y]) for x,y in (("참","0"),("거짓","0"),("논리.모름","0"),("참","-1"))]
        cases += [("검산::삼등분",["2/7"]),("검산::복사",[json.dumps('눈 "높이"🍐\n',ensure_ascii=False)]),
                  ("검산::누적",["[4,8,9]"]),("검산::누적",["[]"]),("검산::삼등분",[str(10**127+3)])]
        def verify(before,after,rows,expected):
            f=w/(str(len(list(w.iterdir())))+".examples")
            args=rows_args(rows)
            pinned=run("pin-examples",*sample(before),f,*args)
            assert f.read_bytes()==canonical(read(f))
            incoming=[f,digest(f)]
            a=run("run-examples",*sample(before),*incoming)
            b=run("run-examples",*sample(after),*incoming)
            assert a==dict(pinned,action="run")
            base=["compare-examples",*sample(before),*sample(after),*incoming]
            report=run(*base)
            previous=json.loads(test_scalar.cli(*request(before,after),*args,exe=OLD))
            for row,x,y,z in zip(report["results"],a["results"],b["results"],previous["results"],strict=True):
                assert all(z[k]==v for k,v in row.items()) and all(row[k]==v for k,v in x.items())
                assert row["after"]==y["before"] and row["afterState"]==y["beforeState"]
                assert row["changed"]==(row["beforeState"]!=row["afterState"])
            assert report["changedCases"]==previous["changed"]
            assert report["changedEntries"]==expected==len({r["id"] for r in report["results"] if r["changed"]})
            assert report["entries"]==len({r["id"] for r in report["results"]})
            assert a["imageSha256"]==report["imageSha256"]==previous["beforeImageSha256"]
            assert b["imageSha256"]==report["afterImageSha256"]==previous["afterImageSha256"]
            assert "scopePassed" not in report and "expectedEntries" not in report
            for n in [expected,int(not expected)]:
                result=run(*base,"--changed-entries",n,rc=0 if n==expected else 3)
                assert result==dict(report,scopeSha256=read(OUT/"rebuild.json")["scope"],
                                    expectedEntries=n,scopePassed=n==expected)
            return report,base
        report,base=verify(program,target,cases,2)
        assert [[x["before"],x["after"],x["changed"]] for x in report["results"]]==read(t.prev.OUT/"native.json")["states"]
        verify(target,program,cases[::-1],2)
        verify(program,program,[(cases[0])]*128,0)
        repeated,_=verify(program,target,([cases[2],cases[0]]*64),1)
        assert repeated["changedCases"]==64 and repeated["entries"]==1
        f,h=base[-2:]
        dest=w/"bad.examples"
        pin=["pin-examples",*sample(program),dest]
        keep=rows_args(cases[:1])
        for invalid in [[],["--case"],["--case",""],[*keep,"--keep"],[*keep,"--want","참"],
                        [*keep,"--read-file","x"],["--case","--arg"],[*keep,"--change"]]:
            reject("E_ARGUMENT",*pin,*invalid)
        reject("E_COUNT",*pin,*(keep*129))
        reject("E_ENTRY_DATA",*pin,"--case","검산::삼등분","--arg","2+2")
        reject("E_TYPE",*pin,"--case","검산::삼등분","--arg","참")
        reject("E_ENTRY",*pin,"--case","검산::판독","--arg","참")
        reject("E_NAME",*pin,"--case","검산::없다")
        reject("E_COUNT",*base,"--changed-entries",5)
        reject("E_ARGUMENT",*base,"--keep",1)
        for i in (2,4):
            altered=base.copy();altered[i]="0"*64
            reject("E_REVISION",*altered)
        for path,code in [(task,"E_PROBE_EFFECT"),(zero,"E_ZERO_DIVIDE")]:
            reject(code,"pin-examples",*sample(path),dest,"--case","주함수")
        assert not dest.exists()
        reject("E_EXPECT",*base[:-1],"0"*64)
        reject("E_IDENTITY",*base[:3],*sample(board),f,h)
        for key,error in [("packageId","E_EXAMPLES"),("contractsSha256","E_EXAMPLES"),("id","E_EXAMPLES"),
                          ("want","E_PACKAGE"),("empty","E_COUNT"),("format","E_PACKAGE")]:
            copy=read(f)
            if key=="id":copy["cases"][0][key]=copy["cases"][-1][key]
            elif key=="want":copy["cases"][0][key]="0"
            elif key=="empty":copy["cases"]=[]
            else:copy[key]="0"*64
            dest.write_bytes(canonical(copy))
            reject(error,"run-examples",*sample(program),dest,digest(dest))
        assert digest(f)==h
        return dict(states=report["results"],checkedRows=2*len(cases)+256,errors=dict(failures),
            repeated=repeated["changedCases"],distinctChanged=repeated["changedEntries"],limit=128)

def compare_evidence(actual,original):
    # Independent packs mint fresh identities. Keep the original UUIDs in the
    # receipt. Require a bijection per callable, never across revisions of a pack.
    def project(report):
        labels={}
        ids={}
        states=[]
        for row in report["states"]:
            key=row["entry"]
            uid=row["id"]
            assert labels.setdefault(key,uid)==uid and ids.setdefault(uid,key)==key
            states.append(dict(row,id=key))
        return dict(report,states=states)
    return project(actual)==project(original)

def legacy():
    with patch.multiple(prior,EXE=EXE,OLD=OLD,cli=cli):
        earlier=prior.check()
        reg=prior.legacy()
    assert earlier==read(t.prev.OUT/"native.json") and reg==read(t.prev.OUT/"regression.json")
    return dict(earlier=earlier,regressions=reg)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    for name,fn in [("precheck",test_public.check),("native",check),("regression",legacy)]:
        data=fn()
        path=OUT/(name+".json")
        if record and not path.exists():seal(path,data)
        assert compare_evidence(data,read(path)) if name=="native" else read(path)==data
        print("PASS",name,flush=True)

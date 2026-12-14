"""Exercise the same existing checker on source, packages and value proposals."""
import json,subprocess,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import native_roles as previous
import test_diagnostics
import trial_diagnostics as t
from trial_diagnostics import ROOT,OUT,EXE,cli,read,digest,seal

OLD=t.prev.EXE
EXAMPLES=previous.EXAMPLES

def run(*args,exe=EXE):
    return subprocess.run([exe,*map(str,args)],capture_output=True,timeout=30)

def diag(*args,status=2):
    p=run(*args)
    assert p.returncode==status and p.stdout and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
    doc=json.loads(p.stdout)
    assert doc["format"]=="omnis-diagnostic/1" and doc["ok"] is (status==0)
    assert doc["operation"]==("check" if args[0]=="diagnose" else "plan-value")
    assert str(ROOT) not in str(doc)
    if status:assert doc["code"].startswith("E_") and doc["message"] and doc["reason"]
    return doc

def check():
    assert "diagnose-value" in cli("--help")
    q=t.prev.OUT/"전시요금.ons"
    sha=digest(q)
    rev=read(q)["revision"]
    inspected=diag("diagnose",q,status=0)
    assert inspected["revision"]==rev and inspected["packageId"]==read(q)["packageId"]
    table=json.loads(cli("value-roles",q,rev))["sites"]
    def at(i,old="0",new="1",kind=None,ordinal=None):
        row=table[i]
        return [row["statement"]["id"],ordinal or row["at"],kind or row["kind"],old,new]
    assert at(4)[0]==at(5)[0] and at(4)[1:2]==[1] and at(5)[1:2]==[2]
    errors=[]
    def invalid(args,reason,field=None,item=None):
        doc=diag("diagnose-value",*args)
        p=run("plan-value",*args,exe=OLD)
        assert p.returncode==2 and not p.stdout and doc["code"]+": "+doc["message"] in p.stderr.decode(),(args,doc,p.stderr)
        assert doc["reason"]==reason and doc.get("item")==item and doc.get("field")==field,doc
        if item:
            assert doc["revision"]==args[1] and doc["packageId"]==read(args[0])["packageId"]
            if field!="statement":
                assert doc["id"]==args[2+5*(item-1)] and doc["line"]>0 and doc["path"]
        if not item or field=="statement":
            assert not any(k in doc for k in ("id","line","path"))
        errors.append([doc["code"],reason,field,item])
        return doc
    good=[]
    def valid(*args):
        p=run("diagnose-value",*args)
        assert not p.returncode and not p.stderr and json.loads(p.stdout)["ticket"]
        for exe in (EXE,OLD):
            old=run("plan-value",*args,exe=exe)
            assert not old.returncode and not old.stderr and p.stdout==old.stdout
        good.append(len(json.loads(p.stdout)["plan"]["changes"]))
    invalid([],"request")
    invalid([q,"f"*64,*at(0)],"revision")
    invalid([q,rev,*at(0),"ffffffff-ffff-4fff-8fff-ffffffffffff",*at(1)[1:]],"statement","statement",2)
    for args,reason,field in [(at(1,ordinal="0"),"ordinal","at"),(at(1,ordinal="3"),"ordinal","at"),
        (at(1,kind="text"),"type","kind"),(at(1,"--"),"integer","old"),
        (at(1,new="50원"),"integer","new"),(at(1,"99"),"stale","old"),
        (at(1,new="0"),"unchanged","new"),(at(0),"duplicate","site")]:
        invalid([q,rev,*at(0),*args],reason,field,2)
    assert invalid([q,rev,*at(4,"1","3"),*at(5,"1","바꿈")],"integer","new",2)["at"]==2
    valid(q,rev,*at(0),*at(1))
    valid(q,rev,*at(4,"1","3"),*at(5,"1","4"))
    valid(q,rev,*at(0,new="-"+"9"*100))
    assert digest(q)==sha
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        home=Path(tmp)
        for src in EXAMPLES:
            info=diag("diagnose",src,status=0)
            assert info["input"]=="source" and info["statements"]>0
        assert not list(home.iterdir())
        src=home/"검사 대상.omni"
        pack=home/"검사 결과.ons"
        header="1 함수 주함수\n1-1 출력 "
        for content in ['1 foo',header+'정수\n1-2 반환 "글자"',header+'정수\n1-2 반환 미정의']:
            src.write_bytes(content.encode())
            doc=diag("diagnose",src)
            p=run("pack",pack,src,exe=OLD)
            assert p.returncode==2 and not pack.exists()
            assert f':{doc["line"]} [{doc["path"]}] {doc["code"]}: {doc["message"]}' in p.stderr.decode()
            assert src.read_bytes()==content.encode()
        src.write_bytes((header+"분수\n1-2 반환 1/0").encode())
        assert diag("diagnose",src,status=0)["statements"]==3
        assert b"E_ZERO_DIVIDE" in run("run",src).stderr
        for kind,output,value,old,new,bad,reason in [
            ("boolean","판정","참","true","false","모름","boolean"),
            ("text","글자",'""',"",'단어 "하나"',"x","stale")]:
            src.write_bytes((header+output+"\n1-2 반환 "+value).encode())
            target=home/(kind+".ons")
            cli("pack",target,src)
            before=digest(target)
            r=read(target)["revision"]
            row,=json.loads(cli("value-roles",target,r))["sites"]
            args=[target,r,row["statement"]["id"],1,kind]
            invalid([*args,bad,new],reason,"old",1)
            if kind=="boolean":invalid([*args,old,bad],reason,"new",1)
            valid(*args,old,new)
            assert digest(target)==before
        bad=home/"bad.ons"
        bad.write_bytes(q.read_bytes().replace(rev.encode(),b"f"*64))
        assert diag("diagnose",bad)["ok"] is False
        assert diag("diagnose",pack)["code"]=="E_IO"
        assert diag("diagnose")["code"]=="E_ARGUMENT"
    return dict(errors=errors,validChanges=good,examples=len(EXAMPLES),oldTicketBytes=True,
        invalidSources=3,checksWithoutExecution=True,malformedPackage=True,unknownIsNotFalse=True)

def legacy():
    with patch.multiple(previous,EXE=EXE,OLD=OLD,cli=cli):
        proof=previous.check()
        assert proof==read(t.prev.OUT/"native.json")
        result=previous.legacy()
        assert result==read(t.prev.OUT/"regression.json")
        return dict(**result,roleExamples=len(proof["examples"]),previousNative=digest(t.prev.OUT/"native.json"))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    for name,fn in [("native",check),("precheck",test_diagnostics.check),("regression",legacy)]:
        data=fn()
        f=OUT/(name+".json")
        if "--record" in sys.argv and not f.exists():seal(f,data)
        assert data==read(f)
        print("PASS",name,data,flush=True)

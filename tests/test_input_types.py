"""Exercise real previews, unique declaration renames, and refusal paths on fresh files."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unicodedata
from test_build_types import OUT,ROOT,FILES,STAGE,TOOL,digest,ok,EXPECTED

CLIENT=ROOT/"experiments/ai_view/input_types.py"

def main(out=OUT):
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder)
        base=work/"원본.ons"
        dest=work/"새파일.ons"
        base.write_bytes((OUT/"두좌표.ons").read_bytes())
        data=json.loads((OUT/"types.json").read_bytes())
        existing=base.read_bytes()
        tests=[]
        def cmd(*args,src=base,error=None,func="가로"):
            res=subprocess.run([sys.executable,"-X","utf8",CLIENT,src,func,*args],capture_output=True,timeout=30)
            if error:
                assert res.returncode and not res.stdout and error in res.stderr.decode(),(res.stderr,args)
                tests.append(error)
            else:
                assert not res.returncode and not res.stderr,res.stderr
                return json.loads(res.stdout)
        selects=["--module","화면","--rename","화면위치"]
        rename=cmd(*selects)
        assert rename["target"]["id"]==data["example"]["editedId"] and rename["candidates"]==1
        assert cmd(func=unicodedata.normalize("NFD","가로"),*selects)==rename
        assert cmd("--module","공간")["target"]["id"]==data["example"]["untouchedId"]
        assert cmd("--module","오타")["status"]=="missing" and cmd(func="없음")["status"]=="missing"
        same=cmd("--rename","화면위치")
        assert same["status"]=="ambiguous" and same["candidates"]==2 and "target" not in same
        cmd("--rename","화면위치","--expect-window",same["window"],"--out",dest,error="E_AMBIGUOUS")
        other=cmd("--module","그림","--rename","화면위치")
        cmd("--module","그림","--rename","화면위치","--expect-window",other["window"],"--out",dest,error="E_MISSING")
        change=["--expect-window",rename["window"],"--out",dest]
        cmd("--module","공간","--rename","화면위치",*change,error="E_STALE")
        cmd("--module","화면","--rename","다른이름",*change,error="E_STALE")
        clone=work/"복사본.ons"
        clone.write_bytes(existing)
        cmd(*selects,*change,src=clone,error="E_STALE")
        cmd(*selects,"--expect-window",rename["window"],"--out",base,error="E_EXISTS")
        assert not dest.exists()
        result=cmd(*selects,*change)
        assert result["candidateRevision"]==data["example"]["after"]["revision"]
        assert dest.read_bytes()==(OUT/"화면위치.ons").read_bytes()
        cmd(*selects,*change,error="E_EXISTS")
        obc=work/"확인.obc"
        ok(TOOL,"build",dest,obc)
        ok(TOOL,"check",obc)
        assert ok(TOOL,"run",obc).decode().strip()==EXPECTED
        assert base.read_bytes()==existing
        base.write_bytes(dest.read_bytes())
        changed=work/"불허.ons"
        cmd(*selects,"--expect-window",rename["window"],"--out",changed,error="E_STALE")
        assert not changed.exists()
        info={"toolSha256":{n:digest(STAGE/n) for n in FILES},"client":digest(CLIENT),
              "candidate":digest(dest),"input":digest(clone),"errors":tests,
              "record":rename["target"],"revision":result["candidateRevision"],"output":EXPECTED}
        (out/"client.json").write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding="utf8")
        print("PASS one unique edit and",len(tests),"refusals")

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    main(parser.parse_args().out)

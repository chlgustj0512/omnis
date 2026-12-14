"""Extract the package and exercise the user path, including other pairs of revisions."""
from test_restore_query import (ROOT, TOOL, OUT, SCRIPT, SRC, IMAGE, ok, read, digest, record,
                                pairs, tempfile, Path, json, base, get)
from package_build_args import STAGE, FILES, DEMO, SAMPLE, ZipFile, ZipInfo, ZIP_DEFLATED, single_process
import subprocess

NAME="OMNIS_조건으로찾기_Windows-x64.zip"
def gallery():
    return [*(STAGE/f for f in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,SAMPLE,SAMPLE.parent/"바꾼주문.ons",
            SCRIPT,SRC,IMAGE,SCRIPT.with_name("먼저읽기.txt")]

def inspect(w,archive):
    d=w/"프로그램 확인";d.mkdir()
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))==len(gallery())
        for file in gallery():
            raw=z.read(file.name)
            assert raw==file.read_bytes()
            (d/file.name).write_bytes(raw)
    exe=d/TOOL.name
    b=w/"new.obc"
    ok(exe,"build",d/SRC.name,b)
    assert digest(b)==digest(IMAGE)
    single_process([exe,"run",d/IMAGE.name,*get("checks")["matrix"][15]["args"]],w)
    p=w/"cases";p.mkdir()
    cases={tag:basis for tag,basis,panel in pairs(p)}
    checks={}
    def test(key,opts,match,*,answer="0",want="",tag="",raw=None,fail=False):
        init=set(d.iterdir())
        params=["pwsh","-NoProfile"]
        if raw is None:
            params.extend(["-File",d/SCRIPT.name,*opts])
            if tag:
                for k,v in zip(("이전파일","이전판본","현재파일","현재판본"),cases[tag][:4],strict=True):
                    params.extend(["-"+k,v])
        else:
            params.extend(["-Command","& ./입력찾기.ps1 "+raw])
        r=subprocess.run(params,cwd=d,capture_output=True,input=(answer+"\n").encode(),timeout=60)
        out=r.stdout.decode();err=r.stderr.decode()
        assert bool(r.returncode)==fail and bool(err)==fail and match in (err if fail else out),(key,out,err)
        outcome=dict(rejected=fail,saved=bool(want),observed=match)
        if want:
            folder,=set(d.iterdir())-init
            target,=folder.iterdir()
            assert target.name=="복구.ons"
            result=read("restore")["cases"][tag or "orders"]["sets"][want]
            assert digest(target)==result["candidate"]
            outcome.update(sha256=digest(target),selected=want)
            if not tag:
                image=w/(key+".obc")
                ok(exe,"build",target,image)
                # Debug provenance embeds the ONS basename. Keep both controls.
                seed_image=w/(key+".seed.obc")
                ok(base.release.FRESH,"build",target,seed_image)
                assert digest(image)==digest(seed_image)
                canonical=folder/"candidate.ons";canonical.write_bytes(target.read_bytes())
                comparison=w/(key+".canonical.obc")
                ok(exe,"build",canonical,comparison)
                assert digest(comparison)==result["image"]
                outcome.update(image=digest(image),canonical=digest(comparison))
                outcome["result"]=ok(exe,"run",image).decode().strip()
                assert outcome["result"]==read("archive")["outputs"]["restore"+want]["result"]
        else:assert init==set(d.iterdir()),key
        checks[key]=outcome

    test("open",[],"수량   3 → 2")
    test("preview",["-입력","수량","-오른쪽","1"],"2번  복구  수량   2",answer="1")
    test("english",["-Field","수량","-Right","1","-CurrentInteger","3"],"2번  복구  수량   2")
    test("cancel",["-입력","상품","-저장"],"취소했습니다")
    test("save",["-입력","수량","-오른쪽","1","-저장"],"파일 전체 확인",answer="1",want="2")
    test("saveTwo",[],"파일 전체 확인",raw="-입력 수량,포장 -오른쪽 1 -저장",answer="1",want="1.2")
    test("bool",["-입력","포장","-현재판정","참","-이전판정","false"],"1번  복구  포장   거짓")
    test("text",["-입력","상품","-이전글자","우유","-함수","주문"],'3번  복구  상품   "우유"')
    test("wrongSide",["-입력","수량","-왼쪽","1","-저장"],"요청보다 적습니다",fail=True,answer="1")
    test("wrongType",["-입력","수량","-현재글자","3"],"요청보다 적습니다",fail=True)
    test("twoTypes",["-입력","수량","-현재글자","3","-현재정수","3"],"한 종류로",fail=True)
    test("duplicate",[],"두 번",raw="-입력 수량,수량 -저장",fail=True,answer="1")
    test("empty",["-Save"],"입력을 지정",fail=True)
    test("instead",["-입력","수량","-개수","0"],"개수를 확인",fail=True)
    test("bad",["-입력","수량","-개수","1+0"],"개수를 확인",fail=True)
    test("quote",["-입력","상품","-현재글자",'차")])'],"요청보다 적습니다",fail=True)
    test("partial",["-현재판본","0"*64],"함께 지정",fail=True)
    test("many",["-Field","a"],"요청보다 많습니다",tag="list97",fail=True)
    test("all",["-입력","a","-개수","4","-Save"],"파일 전체 확인",tag="list97",answer="1",want="1.2.3.4")
    test("single",["-입력","a","-현재정수","9","-이전정수","3","-저장"],"파일 전체 확인",tag="list97",answer="1",want="2")
    test("signed",["-입력","a","-이전정수","-0"],"복구  a   -0",tag="minus-zero")
    test("large",["-입력","a","-현재정수",str(10**200)],"복구  a   3",tag="large")
    test("emptyText",["-입력","상품","-현재글자",""],"1번  복구",tag="odd-text")
    value=read("restore")["cases"]["odd-text"]["panel"]["menu"]["changes"][1]["input"]["value"][1]
    test("nfd",["-입력","상품","-현재글자",value,"-저장"],"파일 전체 확인",tag="odd-text",answer="1",want="2")
    test("limit",[],"명령 길이",raw="-입력 상품 -현재글자 ('가'*30200)",fail=True)
    cases["orders"][3]="f"*64
    test("stale",["-입력","수량","-저장"],"옴니스 검사가 실패",fail=True,tag="orders",answer="1")
    assert all(digest(d/f.name)==digest(f) for f in gallery())
    return checks

def bundle():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        w=Path(tmp);a=w/NAME
        with ZipFile(a,"w") as z:
            for f in gallery():
                z.writestr(ZipInfo(f.name,(2026,12,13,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
        checks=inspect(w,a)
        (OUT/NAME).write_bytes(a.read_bytes())
    record("package",dict(files={p.name:digest(p) for p in gallery()},checks=checks,archive=NAME,
                          sha256=digest(OUT/NAME),bytes=(OUT/NAME).stat().st_size))
    print("PASS",len(checks),digest(OUT/NAME))
if __name__=="__main__":bundle()

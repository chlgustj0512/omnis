"""Actual locked programs, no fabricated slider output. Vary only one bonus literal."""
from test_instruction import EXE,BEFORE,ROOT,calls,digest,checked,save,get,Path,tempfile,sys,json,stats,shutil
from test_instruction_links import SAMPLE,TARGET
from source_fixture import pin
from decode_instructions import decode

VALUE="126f489c-600c-4e69-a52f-5910b15e38f0"
def variants(w):
    original=json.loads(calls.LIB.read_bytes())
    rows=[]
    for bonus in range(6):
        folder=w/str(bonus);folder.mkdir()
        lib=folder/"점수.ons";lock=folder/"점수.lock"
        if bonus==2:shutil.copyfile(calls.LIB,lib)
        else:checked(EXE,"patch",calls.LIB,original["revision"],lib,VALUE,"value",str(bonus))
        new=json.loads(lib.read_bytes())
        expected=json.loads(calls.LIB.read_bytes())
        target,=[r for r in expected["nodes"]if r["id"]==VALUE]
        assert target["attributes"]=={"value":["integer","2"]}
        target["attributes"]["value"][1]=str(bonus)
        expected["revision"]=new["revision"]
        assert expected==new
        report=json.loads(checked(EXE,"lock",lock,lib,"경기","리그").stdout)
        assert report==json.loads(lock.read_bytes()) and report["imports"][0]["revision"]==new["revision"]
        if bonus==2:assert digest(lock)==digest(calls.LOCK)
        else:
            for command in ["go","layout","build"]:
                bad=folder/"never.obc"
                args=[bad] if command=="build" else []
                checked(EXE,command,SAMPLE,*args,"--lock",calls.LOCK,"--library",lib,fail="E_REVISION")
                assert not bad.exists()
        opts=["--lock",lock,"--library",lib]
        new_image=folder/"현재.obc";ref=folder/"이전.obc"
        checked(BEFORE,"build",SAMPLE,ref,*opts)
        desc=stats(EXE,SAMPLE,new_image,*opts)
        assert digest(ref)==digest(new_image)
        doc=json.loads(checked(EXE,"layout",SAMPLE,*opts,"--callers",TARGET).stdout)
        assert doc["artifactSha256"]==digest(new_image) and doc["lockSha256"]==digest(lock)
        base=get("callers")["demo"]["query"]
        assert doc==dict(base,artifactSha256=digest(new_image),lockSha256=digest(lock),units=doc["units"])
        assert doc["units"][1]==dict(base["units"][1],revision=new["revision"])
        d=decode(new_image.read_bytes())
        assert len(d["links"])==desc["callEdges"]==6
        before={f:digest(f)for f in folder.iterdir()}
        scores=[]
        for name,answer in [("예선",18+2*bonus),("결승",15+bonus),("주함수",33+3*bonus)]:
            direct=int(checked(EXE,"go",SAMPLE,name,*opts).stdout)
            assert direct==answer==int(checked(EXE,"run",new_image,name).stdout)==int(checked(BEFORE,"run",new_image,name).stdout)
            scores.append(direct)
        assert scores[0]+scores[1]==scores[2]
        assert before=={f:digest(f)for f in folder.iterdir()}
        rows.append(dict(bonus=bonus,scores=scores,revision=new["revision"],library=digest(lib),
                         lock=digest(lock),artifact=digest(new_image)))
    assert all(len({r[k]for r in rows})==6 for k in ("revision","library","lock","artifact"))
    return rows

def mix(w):
    second=w/"다른원문.omni";lib=w/"다른묶음.ons"
    second.write_bytes(pin("1 함수 더하기 모듈:둘째 범위:공개\n1-1 입력 a 종류:정수\n1-2 출력 정수\n1-3 반환 a+7\n",
                           "other",1,True).encode())
    checked(EXE,"pack",lib,second)
    lock=w/"두 꾸러미.lock";other=w/"역순.lock"
    first=[calls.LIB,"경기","리그"];extra=[lib,"둘째","추가"]
    checked(EXE,"lock",lock,*first,*extra)
    checked(EXE,"lock",other,*extra,*first)
    assert lock.read_bytes()==other.read_bytes()
    source=w/"두 꾸러미.omni"
    source.write_bytes(("1 함수 주함수\n1-1 입력 점수 종류:정수\n1-2 출력 정수\n"
           "1-3 반환 추가::더하기(리그::계산(리그::기록(점수:점수)))\n").encode())
    opts=["--lock",lock,"--library",lib,"--library",calls.LIB]
    assert int(checked(EXE,"go",source,*opts,"--arg","13").stdout)==22
    assert int(checked(EXE,"go",source,"--library",calls.LIB,"--arg","13","--library",lib,"--lock",other).stdout)==22
    image=w/"mixed.obc";checked(EXE,"build",source,image,*opts)
    assert checked(EXE,"run",image,"--arg","13").stdout.strip()==b"22"
    file=w/"읽을 파일";file.write_bytes(b"Az")
    reader=w/"읽기.omni"
    text=(ROOT/"examples/files/첫바이트.omni").read_text("utf8")
    reader.write_bytes((text+"\n3 함수 추가점수\n3-1 출력 정수\n3-2 반환 추가::더하기(2)\n").encode())
    out=checked(EXE,"go",reader,"--library",lib,"--read-file",file,"--lock",lock,"--library",calls.LIB).stdout.decode().strip()
    assert out=="성공(성공(있음(65)))",out
    bad=w/"거절.lock"
    tests=[
        ("E_ARGUMENT",["lock",bad,lib,"둘째"]),
        ("E_IMPORT",["lock",bad,*first,lib,"둘째","리그"]),
        ("E_IMPORT",["lock",bad,*first,*first]),
        ("E_IMPORT",["lock",bad,calls.LIB,"훈련","다른별명"]),
        ("E_CONFLICT",["lock",lock,*first]),
        ("E_ARGUMENT",["go",source,"--library",lib]),
        ("E_ARGUMENT",["go",source,*opts,"--lock",lock]),
        ("E_IMPORT",["go",source,"--lock",lock,"--library",lib]),
        ("E_IMPORT",["go",source,"--lock",lock,"--library",lib,"--library",lib]),
        ("E_ENTRY",["go",source,*opts,"--read-file",file]),
        ("E_ENTRY",["go",source,*opts,"--arg"]),
        ("E_ENTRY",["go",source,*opts,*["--arg","3"]*65])]
    for status,args in tests:
        checked(EXE,*args,fail=status)
        assert not bad.exists() and digest(lock)==digest(other)
    return dict(twoLibraries=digest(image),lock=digest(lock),read=out,rejected=[a for a,b in tests])
def run(w):
    before={p:digest(p)for p in (SAMPLE,calls.LIB,calls.LOCK)}
    result=dict(binary=digest(EXE),source=digest(SAMPLE),changed=VALUE,variants=variants(w),mixed=mix(w))
    assert all(digest(p)==h for p,h in before.items())
    return result
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("games",r)
    print("PASS",[v["scores"] for v in r["variants"]],r["mixed"]["read"])

"""Resolve the corpus programs whose default entry needs an explicit name or data."""
from test_portable import ROOT,EXE,STAGE,FILES,digest,save,get,checked,execute,copy_exe,Path,tempfile,read
import json

def compare(w):
    exe=copy_exe(w)
    data=ROOT/"examples/files/인사.txt"
    todo={k for k,v in get("values")["programs"].items() if v["result"][0]=="E_ENTRY"}
    cases={
        "circuits/조작패드.omni":["패드::선택신호","--arg","0b11110010","--arg","0"],
        "collections/첫경기정정.omni":["첫경기정정","--arg","5"],
        "collections/추가경기.omni":["주함수","--arg","참"],
        "files/점수와읽기순서.omni":["주함수","--read-file",data,"--arg","참"],
        "files/줄바꿈세기.omni":["완료","--arg","3"],
        "modules/경기.omni":["경기::계산","--arg","경기::기록(점수:4)"],
        "modules/훈련.omni":["훈련::계산","--arg","훈련::기록(점수:4)"],
        "package/점수.omni":["점수더하기","--arg","3","--arg","9"],
        "effects/기준.ons":["경기::기존","--read-file",data],
        "effects/후보.ons":["경기::기존","--read-file",data],
    }
    args={"examples/"+k:v for k,v in cases.items()}
    args["src/bootstrap/bind/이름연결.omni"]=["이름연결::조회","--arg","[]"]
    args["src/bootstrap/bind/형식추론.omni"]=["형식추론::수신종류","--arg","[]","--arg","[]"]
    expected={"examples/upgrades/"+k for k in ("v1.ons","v2.ons","후보.ons")}
    assert todo-set(args)==expected and not set(args)-todo
    result={}
    for i,(name,a) in enumerate(args.items()):
        path=ROOT/name;dest=w/f"{i}.obc"
        checked(exe,"build",path,dest)
        p=checked(exe,"go",path,*a)
        assert p.stdout==checked(STAGE/FILES[0],"run",dest,*a).stdout
        result[name]=dict(args=[str(x) if x!=data else "examples/files/인사.txt" for x in a],
                          value=p.stdout.decode().strip())
    assert result["examples/modules/경기.omni"]["value"]=="6" and result["examples/modules/훈련.omni"]["value"]=="12"
    for name in expected:
        nodes=read(ROOT/name)["nodes"]
        assert {n["kind"] for n in nodes}=={"record","field"}
        checked(exe,"go",ROOT/name,fail="E_ENTRY")
    checked(exe,"go",ROOT/"src/bootstrap/bind/이름연결.omni","이름연결::앞부분같음",
            "--arg","[1]","--arg","[1]","--arg","1",fail="E_VISIBILITY")
    return dict(binary=digest(exe),explicit=result,typesOnly=sorted(expected),hiddenRejected=True,input=digest(data))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:rep=compare(Path(td))
    save("entries",rep)
    print("PASS",len(rep["explicit"]),len(rep["typesOnly"]))

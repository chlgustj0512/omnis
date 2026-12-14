"""Matched sensor programs; Python's control derives its own use graph from AST."""
import ast
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from operator_review import ROOT, OperatorReview, package_review, run
from operator_owners import EXE
from source_fixture import pin

SENSOR=ROOT/"examples/edit/센서눈금.omni"
TASKS={
    "limit":(7,"음수는 0, 15보다 큰 정수는 15로 만드는 함수 이름을 눈금한계로 바꿔 줘.","별::제한","눈금한계"),
    "fuel":(24,"연료눈금에서 직접 쓰는 네 칸 순환 변환 함수 이름을 연료변환으로 고쳐 줘.","솔::변환","연료변환"),
    "vibration":(97,"진동기록에서 직접 쓰는 네 칸 순환 변환 함수 이름을 진동변환으로 고쳐 줘.","별::변환","진동변환"),
    "shared":(97,"함께보기에서 직접 쓰는 네 칸 순환 변환 함수 하나를 공동변환으로 고쳐 줘. 해당 함수가 여럿이면 수정을 보류해.",None,"공동변환"),
}

PYTHON="""def wrap(v, w): return v % (2 ** w)
def saturate(v, w): return max(0,min(v,2 ** w-1))
def 솔__변환(v: int): return wrap(v,4)
def 별__변환(v: int): return wrap(v,4)
def 별__제한(v: int): return saturate(v,4)
def 연료눈금(v): return 솔__변환(v)
def 진동기록(v): return 별__변환(v)
def 함께보기(v): return [별__변환(v),솔__변환(v),솔__변환(v)]
def 주함수(): return [연료눈금(18),진동기록(-1),별__제한(22)]
"""


def prepare(work,size):
    src=SENSOR.read_text(encoding="utf8")
    py=PYTHON
    for i in range(8,size+1):
        width=(3,6,8,12,16)[i%5]
        src+=f"\n{i} 함수 예비{i}\n{i}-1 입력 값 종류:정수\n{i}-2 출력 무부호정수<{width}>\n{i}-3 반환 무부호정수<{width}>.순환(값)\n"
        py+=f"def 예비{i}(v: int): return wrap(v,{width})\n"
    text=work/"센서눈금.omni"
    package=text.with_suffix(".ons")
    text.write_text(pin(src,f"sensor-ref-{size}",1,True),encoding="utf8")
    run([EXE,"pack",package,text])
    return package,py


def python_review(source,name,destination):
    rev=sha256(source.encode()).hexdigest()
    tree=ast.parse(source)
    declarations={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name not in ("wrap","saturate")}
    rows=[]
    refs=defaultdict(dict)
    for owner,fn in declarations.items():
        label=owner.replace("__","::")
        for node in ast.walk(fn):
            if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):
                rows.append((owner,label,"-",["integer"],"integer"))
            if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name):
                continue
            target=node.func.id
            if target in declarations:
                refs[target][owner]=label
            if target in ("wrap","saturate"):
                width=ast.literal_eval(node.args[1])
                rows.append((owner,label,target,["integer"],f"unsigned<{width}>"))

    def rename(uid):
        # These trusted fixtures have only statically bound top-level functions.
        if uid=="주함수":
            raise ValueError("E_ENTRY")
        prefix=uid.rpartition("__")[0]
        new=prefix+"__"+name if prefix else name
        if new in declarations or destination.exists():
            raise ValueError("E_NAME_OR_OUTPUT")
        candidate=ast.parse(source)
        for n in ast.walk(candidate):
            if isinstance(n,ast.FunctionDef) and n.name==uid: n.name=new
            if isinstance(n,ast.Name) and n.id==uid: n.id=new
        text=ast.unparse(candidate)
        compile(text,"<sensor>","exec")
        with destination.open("x",encoding="utf8",newline="\n") as f: f.write(text)
        return {"status":"renamed","id":uid,"revision":sha256(text.encode()).hexdigest()}
    return OperatorReview(rev,rows,lambda ids:{uid:refs[uid] for uid in ids},rename,"python",name)


def check_outcome(exe,lang,package,py,dest,receipt,task):
    _,_,wanted,name=TASKS[task]
    if receipt.get("status")!="renamed":
        assert not dest.exists()
        return receipt.get("status")=="stopped" and wanted is None
    uid=receipt["id"]
    if lang=="omnis":
        original=json.loads(package.read_bytes())
        candidate=json.loads(dest.read_bytes())
        node,=(n for n in original["nodes"] if n["id"]==uid)
        attrs=node["attributes"]
        owner="::".join(filter(None,(attrs.get("module"),attrs["name"])))
        attrs["name"]=name
        assert candidate["revision"]==receipt["revision"] and candidate["revision"]!=original["revision"]
        assert {k:v for k,v in candidate.items() if k!="revision"}=={k:v for k,v in original.items() if k!="revision"}
        image=dest.with_suffix(".obc")
        run([exe,"build",dest,image])
        assert run([exe,"run",image]).decode().strip()=="[2, 15, 15]"
        assert run([exe,"run",image,"함께보기","--arg","-1"]).decode().strip()=="[15, 15, 15]"
    else:
        owner=uid.replace("__","::")
        new=owner.rpartition("::")[0]
        new=(new+"__" if new else "")+name
        text=dest.read_text(encoding="utf8")
        assert sha256(text.encode()).hexdigest()==receipt["revision"]
        original=ast.parse(py)
        restored=ast.parse(text)
        for n in ast.walk(restored):
            if isinstance(n,ast.FunctionDef) and n.name==new: n.name=uid
            if isinstance(n,ast.Name) and n.id==new: n.id=uid
        assert ast.dump(original)==ast.dump(restored)
        env={}
        exec(compile(text,"<sensor>","exec"),env)
        assert env["주함수"]()==[2,15,15] and env["함께보기"](-1)==[15,15,15]
    return owner==wanted

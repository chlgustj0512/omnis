"""Rename the field read by a named game operation; file, address and declaration are undisclosed."""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from binding_table_trials import pin
from call_site_trials import main as trials
from benchmark import Counts, measure
from compare import wire
from function_fields import find_reads
from omnis_view import ROOT, native
from source_bindings import SourceIndex, facts


OUT=ROOT/"output/bit-inference-0.23/discovery"
MODES=("omnis-full","omnis-catalog","python-full","python-catalog")
TASKS={k:(f"{k}에서 읽기를 실행할 때 읽는 점수 칸의 이름을 득점으로 바꿔 줘. 다른 모듈의 점수는 보존해 줘.",k)
       for k in ("경기","연습")}
RULE=("Select the module, function and field to search for the requested rename. Use their original Korean names. "
      "The same tool searches the named function, resolves its field reads, creates a candidate only for one "
      "unique declaration, then checks its identity and outputs. Return the three strings as JSON.")
SCHEMA={"type":"object","properties":{k:{"type":"string"} for k in ("module","function","field")},
        "required":["module","function","field"],"additionalProperties":False}
RENAME_RULE=("Specify the module and function to search. oldField is a single field identifier currently read "
             "there, newName is the requested replacement identifier. The tool resolves its reads and verifies "
             "the candidate. Return the four names in Korean.")
RENAME_SCHEMA={"type":"object","properties":{k:{"type":"string"} for k in ("module","function","oldField","newName")},
               "required":["module","function","oldField","newName"],"additionalProperties":False}
DATA="from dataclasses import dataclass\n@dataclass\nclass 선수:\n    점수: int\n"
PY={"패드":"def 선택신호(신호: int, 시작: int):\n    if not 0 <= 시작 <= 6: return ('err','E_RANGE')\n    return ('ok',(신호 >> 시작) & 3)\n",
    "경기":DATA+"""def 읽기(신호: int, 시작: int):
    명단 = [선수(5),선수(7),선수(9)]
    상태, 위치 = 선택신호(신호,시작)
    if 상태 == 'err': return (상태,위치)
    if 위치 >= len(명단): return ('ok',None)
    고른선수: 선수 = 명단[위치]
    return ('ok',고른선수.점수)
""",
    "연습":DATA+"""def 읽기():
    연습생: 선수 = 선수(17)
    return 연습생.점수
"""}


def python_edit(answer,goal,new_name):
    mod=answer["module"]
    trees={m:ast.parse(s) for m,s in PY.items()}
    tree=trees[mod]
    fn,=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==answer["function"]]
    classes={n.name:n for n in tree.body if isinstance(n,ast.ClassDef)}
    annotated={n.target.id:n.annotation.id for n in fn.body if isinstance(n,ast.AnnAssign)}
    reads=[n for n in ast.walk(fn) if isinstance(n,ast.Attribute) and isinstance(n.ctx,ast.Load)
           and n.attr==answer["field"] and isinstance(n.value,ast.Name) and n.value.id in annotated]
    owners={annotated[n.value.id] for n in reads}
    if len(owners)!=1:
        raise ValueError("A unique read declaration is required.")
    owner=owners.pop()
    field,=[n.target for n in classes[owner].body if isinstance(n,ast.AnnAssign) and n.target.id==answer["field"]]
    field.id=new_name
    for n in reads:
        n.attr=new_name
    env={}
    for m in ("패드","경기","연습"):
        scope={} if m!="경기" else {"선택신호":env["패드"]["선택신호"]}
        exec(compile(trees[m],m,"exec"),scope)
        env[m]=scope
    values=[env["경기"]["읽기"](a,b) for a,b in ((166,0),(3,0),(0,7))]
    assert values==[("ok",9),("ok",None),("err","E_RANGE")] and env["연습"]["읽기"]()==17
    if mod!=goal:
        raise ValueError("The changed declaration belongs to the other module.")
    assert all(ast.dump(trees[m])==ast.dump(ast.parse(PY[m])) for m in trees if m!=mod)
    return {"module":mod,"owner":owner,"reads":len(reads),"verified":True,
            "revision":sha256(wire({m:ast.unparse(t) for m,t in trees.items()}).encode()).hexdigest()}


def fixtures(work, explicit_rename=False):
    files=[ROOT/"examples/circuits"/p for p in ("조작패드.omni","패드점수.omni")]
    paths=[]
    for i,p in enumerate(files):
        dest=work/p.name
        dest.write_bytes(pin(p.read_text(encoding="utf8"),"pad-search",i,i==0).encode())
        paths.append(dest)
    pkg=work/"base.ons"
    native("pack",pkg,*paths)
    old=json.loads(pkg.read_bytes())
    index=SourceIndex(facts(paths),paths)
    # Gold comes from independent checked package declarations, not model-selected addresses.
    gold={m:json.loads(native("find",pkg,"--kind","field","--module",m,"--name","점수"))["matches"][0]["declaration"]["id"]
          for m in TASKS}
    om_catalog=sorted([n.module,n.name] for n in index.nodes.values() if n.kind=="function" and n.module is not None)
    py_catalog=sorted([m,n.name] for m,s in PY.items() for n in ast.parse(s).body if isinstance(n,ast.FunctionDef))
    assert om_catalog==py_catalog
    catalog={"functions":om_catalog}
    views={}
    for lang,receipt,src in (("omnis",old["revision"],{p.name:p.read_text(encoding="utf8") for p in files}),
                             ("python",sha256(wire(PY).encode()).hexdigest(),{m+".py":s for m,s in PY.items()})):
        views[lang+"-catalog"]={"review":receipt,**catalog}
        views[lang+"-full"]={**views[lang+"-catalog"],"source":src}

    def verify(mode,answer,goal):
        schema=RENAME_SCHEMA if explicit_rename else SCHEMA
        if not isinstance(answer,dict) or set(answer)!=set(schema["required"]) or not all(
                isinstance(v,str) and v for v in answer.values()):
            raise ValueError("Provide every named argument with its nonempty identifier.")
        new_name=answer.get("newName","득점")
        if explicit_rename:
            if new_name!="득점":
                raise ValueError("The proposed replacement is different from the requested new name.")
            answer={"module":answer["module"],"function":answer["function"],"field":answer["oldField"]}
        if mode.startswith("python"):
            try:
                return python_edit(answer,goal,new_name)
            except (ValueError,KeyError) as exc:
                raise ValueError("Select a unique field read in the requested module and function.") from exc
        view,code=find_reads(paths,answer["function"],answer["field"],answer["module"])
        if code:
            raise ValueError(view["status"])
        match,=view["matches"]
        target=match["declaration"]
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            p=Path(tmp)/"candidate.ons"
            native("patch",pkg,old["revision"],p,target["id"],"name",new_name)
            doc=json.loads(p.read_bytes())
            a,b=({n["id"]:n for n in v["nodes"]} for v in (old,doc))
            assert a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==[target["id"]]
            image=p.with_suffix(".obc")
            native("build",p,image)
            for arg,want in ((["주함수"],"성공(있음(9))"),(["연습::읽기"],"17"),
                             (["경기::읽기","--arg","0b00000011","--arg","0"],"성공(없음)"),
                             (["경기::읽기","--arg","0b00000000","--arg","7"],'실패("E_RANGE")')):
                assert all(native("run",f,*arg).strip()==want for f in (p,image))
            if target["id"]!=gold[goal]:
                raise ValueError("The changed declaration belongs to the other module.")
            return {"module":target["module"],"owner":target["owner"],"reads":match["reads"],
                    "verified":True,"revision":doc["revision"]}
    return views,verify,{}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",choices=("qwen2.5-coder:7b","llama3.1:8b"))
    p.add_argument("--out",type=Path,default=OUT)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--rename-request",action="store_true",help="AI가 기존 이름과 새 이름을 모두 지정하는 비교")
    a=p.parse_args()
    dest=a.out/a.model.replace(":","-") if a.model else a.out
    if a.rename_request:
        dest=(a.out/"rename-request"/a.model.replace(":","-")) if a.model else (a.out/"rename-request")
    if a.replay and not a.model:
        p.error("choose a model for replay")
    if a.model and not a.replay and any((dest/s).exists() for s in ("tasks.jsonl","config.json")):
        p.error("use a fresh output directory")
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        views,verify,_=fixtures(Path(tmp),a.rename_request)
        if a.model:
            trials(dest,a.replay,prepare=lambda:(views,verify,{}),tasks=TASKS,modes=MODES,
                   model_name=a.model,python_source="",protocol_for=lambda m,v:(RENAME_RULE,RENAME_SCHEMA) if a.rename_request else (RULE,SCHEMA),
                   query_for=lambda m:{"tool":"open_project","view":"source" if m.endswith("full") else "function-list"},
                   condition="Two named-module natural-language requests. No selected file, row, field ordinal or declaration ID. "
                             "Both views can call the same unique-field search/rename/verify tool. Python models the fixture, without stable IDs.")
        else:
            count=Counts()
            result={}
            for mode in MODES:
                result[mode]={}
                for goal in TASKS:
                    answer={"module":goal,"function":"읽기","field":"점수"}
                    if a.rename_request:
                        answer={"module":goal,"function":"읽기","oldField":"점수","newName":"득점"}
                    receipt,host=measure(lambda:verify(mode,answer,goal))
                    exchange={"open":views[mode],"request":{"review":views[mode]["review"],"answer":answer},"receipt":receipt}
                    result[mode][goal]={"context":count(wire(views[mode])),"editRequest":count(wire(exchange["request"])),
                                        "roundTrip":count(wire(exchange)),"host":host,"modelCalls":0,"receipt":receipt}
            (dest/"direct.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
            print("PASS eight edits, independent module and declaration checks")


if __name__=="__main__":
    main()

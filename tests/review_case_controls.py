"""Recount the archived surfaces. Contrast the current edit with Python's
pattern AST and a single checked line replacement on identical inputs."""
import ast
import json
from pathlib import Path
from hashlib import sha256
from difflib import unified_diff
from review_build_cases import ROOT,OUT,Counts,SIZES,START,TAGS,expected,wire,digest

HIST=ROOT/"output/ai-view-0.22/comparison.json"
def source(n,order,typed):
    hints='''from typing import Literal
선택 = tuple[Literal["있음"],int] | tuple[Literal["없음"]]
관측 = tuple[Literal["확인"],선택] | tuple[Literal["미확인"],str]
결과 = tuple[Literal["성공"],관측] | tuple[Literal["실패"],str]
''' if typed else ""
    read="(읽은값: 결과) -> list[int]" if typed else "(읽은값)"
    start="() -> list[list[int]]" if typed else "()"
    head=f'''def 주함수{start}:
    return [판독(("성공",("확인",("있음",0)))),판독(("성공",("확인",("없음",)))),판독(("성공",("미확인","응답 대기"))),판독(("실패","연결 끊김"))]

def 판독{read}:
    기본간격 = 10
    간격 = 0
    match 읽은값:
        case ("성공",("확인",("있음",온도))):
            return [1,온도,간격]
'''
    patterns=['("성공",("확인",("없음",)))','("성공",("미확인",사유))','("실패",이유)']
    cases="".join(f"        case {patterns[i]}:\n            간격 = 설정(기본간격)\n            return [{i+2},간격]\n" for i in order)
    last='        case _:\n            raise ValueError(읽은값)\n'
    fn="(초: int) -> int" if typed else "(초)"
    suffix="() -> int" if typed else "()"
    return hints+head+cases+last+f"\ndef 설정{fn}:\n    return 초\n"+"".join(
        f"\ndef 예비{i}{suffix}:\n    return {i}\n" for i in range(4,n+1))

def view(text):
    doc=ast.parse(text)
    fn=next(n for n in doc.body if isinstance(n,ast.FunctionDef) and n.name=="판독")
    match=next(a for a in fn.body if isinstance(a,ast.Match))
    labels={}
    for case in match.cases:
        a=case.body[0]
        if not isinstance(a,ast.Assign): continue
        assert a.targets[0].id=="간격" and a.value.func.id=="설정" and a.value.args[0].id=="기본간격"
        tags=[v.value.value for v in ast.walk(case.pattern) if isinstance(v,ast.MatchValue)]
        label=" / ".join(tags)
        assert label not in labels
        labels[label]=a.lineno
    return labels

def execute(text):
    # Only the deterministic program above and exact verified variants run.
    env={}
    exec(compile(text,"sensor.py","exec"),env)
    return env["주함수"]()

def audit():
    count=Counts()
    paper=json.loads(HIST.read_bytes())
    result={"archive":digest(HIST),"historical":{},"current":{},"modelCalls":0}
    for name,case in paper["cases"].items():
        result["historical"][name]={}
        for key,value in case["views"].items():
            seen=count(value["text"])
            assert seen==value["tokens"] and len(value["text"].encode())==value["bytes"],(name,key)
            result["historical"][name][key]=seen
    costs=json.loads((OUT/"cost.json").read_bytes())["cases"]
    for n in SIZES:
        order=costs[str(n)]["order"]
        control=result["current"][str(n)]={}
        for kind in ("plain","typed"):
            text=source(n,order,kind=="typed")
            labels=view(text)
            assert list(labels)==[TAGS[i] for i in order] and execute(text)==START
            assert sum(isinstance(x,ast.FunctionDef) for x in ast.parse(text).body)==n
            before=sha256(text.encode()).hexdigest()
            edits=[]
            for i,key in enumerate(TAGS):
                original=text.splitlines(keepends=True)
                lines=original.copy()
                ix=labels[key]-1
                assert lines[ix].strip()=="간격 = 설정(기본간격)"
                lines[ix]=lines[ix].replace("설정(기본간격)","설정(25)")
                diff="".join(unified_diff(original,lines,"a/sensor.py","b/sensor.py",n=0))
                cmd=[before,ix+1,original[ix],lines[ix]]
                assert sha256(text.encode()).hexdigest()==cmd[0]
                candidate=original.copy()
                assert candidate[cmd[1]-1]==cmd[2]
                candidate[cmd[1]-1]=cmd[3]
                after="".join(candidate)
                assert after=="".join(lines) and execute(after)==expected(i)
                assert ast.dump(ast.parse(after))!=ast.dump(ast.parse(text))
                edits.append({"key":key,"command":cmd,"tokens":count(wire(cmd)),"unified":diff,
                              "diffTokens":count(diff),"value":expected(i)})
            control[kind]={"text":text,"sha256":before,"tokens":count(text),"ast":labels,"astTokens":count(wire(labels)),
                           "edits":edits,"labelTokens":count(wire(list(labels)))}
        assert control["typed"]["labelTokens"]==control["plain"]["labelTokens"]
    return result
if __name__=="__main__":
    report=audit()
    (OUT/"controls.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",sum(map(len,report["historical"].values())),[(k,r["plain"]["tokens"],r["typed"]["tokens"]) for k,r in report["current"].items()])

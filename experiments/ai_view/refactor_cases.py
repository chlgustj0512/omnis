"""Checked structural tasks. The oracle uses original source IDs, separately from the view."""
from dataclasses import dataclass
import json
from pathlib import Path
import sys

from omnis_view import ROOT, native
sys.path.insert(0,str(ROOT/"tests"))
from source_fixture import fixed_id,pin


@dataclass(frozen=True)
class Task:
    name: str
    operation: str
    request: str
    entry: str
    before: str
    after: str
    targets: tuple
    anchor: str = ""
    new_name: str = ""
    place: str = "before"


def fixture_id(case,path):
    return fixed_id(f"structural-{case}/0/{path}")


def tasks():
    return [
        Task("field","rename","경기 모듈의 기록 안에 있는 점수 칸의 이름을 득점으로 바꿔 줘. 훈련 모듈의 점수 칸은 그대로 둬.",
             "주함수","[12, 30]","[12, 30]",("16661a6f-438b-434e-9f2e-643acab0b65e",),new_name="득점"),
        Task("ticket","rename","요리 함수의 입력 라면표를 첫작업표로 바꿔 줘. 주함수에서 만든 라면표는 기존 이름을 써야 해.",
             "주함수","성공(성공(13))","성공(성공(13))",(fixture_id("ticket","2-1"),),new_name="첫작업표"),
        Task("score","move","점수에 2를 곱하는 문장을 5를 더하는 문장 바로 앞으로 옮겨 줘.",
             "주함수","30","25",(fixture_id("score","1-40"),),fixture_id("score","1-30")),
        Task("two","move","반복 안의 5를 더하는 문장과 2를 곱하는 문장을 그 순서대로 함께 옮겨 줘. 목적지는 반복 밖의 반환 문장 바로 앞이야. 1을 더하는 문장은 반복 안에 둬.",
             "main","76","34",(fixture_id("two","1-30-20"),fixture_id("two","1-30-30")),fixture_id("two","1-40")),
    ]


def held_out():
    return [
        Task("type","rename","훈련 모듈의 기록 자료형 이름을 훈련기록으로 고쳐 줘. 경기 모듈의 기록과 점수 칸의 이름은 유지해 줘.",
             "주함수","[12, 30]","[12, 30]",("d1249378-fabc-4608-8f9e-4b2499d8867c",),new_name="훈련기록"),
        Task("each","rename","합산 함수 안에서 목록의 각 항목을 받는 반복 변수 점수의 이름을 공백을 포함한 ‘경기 점수’로 바꿔 줘.",
             "주함수","60","60",(fixture_id("each","1-4"),),new_name="경기 점수"),
        Task("loop","move","두 번 곱셈하는 반복문 전체를 3을 더하는 문장 바로 뒤로 옮겨 줘. 반복 안의 곱셈은 그 안에 남겨 줘.",
             "main","7","16",(fixture_id("loop","1-3"),),fixture_id("loop","1-4"),place="after"),
        Task("branch","move","참 분기 안에서 5를 더하는 문장만 거짓 분기의 첫 번째 자식으로 옮겨 줘. 1을 더하는 문장은 그대로 둬.",
             "main","[16, 20]","[11, 30]",(fixture_id("branch","1-4-1-2"),),fixture_id("branch","1-4-2"),place="first"),
    ]


def prepare(task,folder):
    path = folder/"base.ons"
    if task.name in ("field","type"):
        path.write_bytes((ROOT/"examples/modules/점수.ons").read_bytes())
    else:
        if task.name=="two":
            source = ("1 function main\n1-10 output integer\n1-20 var x type:integer value:10\n"
                      "1-30 loop mode:times count:2\n1-30-10 set target:x value:x+1\n"
                      "1-30-20 set target:x value:x+5\n1-30-30 set target:x value:x*2\n1-40 return x\n")
        elif task.name=="loop":
            source=("1 function main\n1-1 output integer\n1-2 var x type:integer value:1\n"
                    "1-3 loop mode:times count:2\n1-3-1 set target:x value:x*2\n"
                    "1-4 set target:x value:x+3\n1-5 return x\n")
        elif task.name=="branch":
            source=("1 function score\n1-1 input active type:boolean\n1-2 output integer\n"
                    "1-3 var x type:integer value:10\n1-4 if value:active\n1-4-1 then\n"
                    "1-4-1-1 set target:x value:x+1\n1-4-1-2 set target:x value:x+5\n"
                    "1-4-2 else\n1-4-2-1 set target:x value:x*2\n1-5 return x\n"
                    "2 function main\n2-1 output list<integer>\n2-2 return list<integer>.of(score(true),score(false))\n")
        elif task.name=="each":
            source=(ROOT/"examples/collections/점수판.omni").read_text(encoding="utf8")
        else:
            example = "tasks/저녁준비.omni" if task.name=="ticket" else "edit/점수규칙.omni"
            source = (ROOT/"examples"/example).read_text(encoding="utf8")
        original = folder/"source.omni"
        original.write_bytes(pin(source,"structural-"+task.name,0,True).encode())
        native("pack",path,original)
    if native("run",path,task.entry).strip()!=task.before:
        raise AssertionError("original output")
    return path


def oracle(task,base,candidate,changed):
    old = json.loads(base.read_bytes())
    new = json.loads(candidate.read_bytes())
    if tuple(changed)!=task.targets:
        raise ValueError("the edit targeted a different declaration or statement")
    before = {n["id"]:n for n in old["nodes"]}
    after = {n["id"]:n for n in new["nodes"]}
    if task.operation=="rename":
        uid, = task.targets
        if after[uid]["attributes"]["name"]!=task.new_name:
            raise ValueError("unexpected declaration name")
        if {k for k in before if before[k]!=after[k]}!={uid}:
            raise AssertionError("unrelated rename")
    else:
        if task.place in ("first","last"):
            children=[e["id"] for e in after[task.anchor]["children"]]
            start=0 if task.place=="first" else len(children)-len(task.targets)
        else:
            children=next([e["id"] for e in n["children"]] for n in new["nodes"]
                          if any(e["id"]==task.anchor for e in n["children"]))
            anchor=children.index(task.anchor)
            start=anchor-len(task.targets) if task.place=="before" else anchor+1
        if start<0 or tuple(children[start:start+len(task.targets)])!=task.targets:
            raise ValueError("unexpected destination or block order")
    results=[native(cmd,candidate,task.entry).strip() for cmd in ("run","run-ir")]
    image=candidate.with_suffix(".obc")
    native("build",candidate,image)
    results.append(native("run",image,task.entry).strip())
    if results!=[task.after]*3:
        raise ValueError("execution result differs from the task")
    if task.name=="ticket" and native("trace-tasks",base)!=native("trace-tasks",candidate):
        raise AssertionError("rename changed scheduling")
    return results

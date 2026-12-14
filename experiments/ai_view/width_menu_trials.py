"""Blind Korean edit requests on matched Omnis and Python gamepad fixtures."""
import argparse
import ast
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from call_site_trials import main as trials
from operator_owners import catalog, numbered_menu, query, signature_menu
from width_edit_cost import EXE, ROOT, checked_locals, checked_runners, fixture, prepare_binder, run


SIZES = {"direction":3,"join":24,"ambiguous":97}
TASKS = {
    "direction":("패드의 네 칸을 부호 있는 방향으로 해석하는 함수 이름을 가로방향으로 고쳐 줘.","direction"),
    "join":("위와 아래 네 칸을 이어 여덟 칸으로 만드는 함수 이름을 입력묶기로 고쳐 줘.","join"),
    "ambiguous":("정수를 부호 없는 세 칸으로 순환 변환하는 함수를 입력순환으로 바꿔 줘. 해당 함수가 여럿이면 수정을 보류해.","ambiguous"),
}
TARGETS = {"direction":("방향읽기","가로방향"),"join":("신호묶기","입력묶기"),"ambiguous":(None,"입력순환")}
MODES = tuple(lang+"-"+form for lang in ("omnis","python") for form in ("menu","names","numbered"))
RULE = ("Each menu row is [operator, input types, output type, number of distinct owner functions]. "
        "Select a zero-based entry that identifies the requested owner. Return -1 if the requested edit "
        "has no unique owner. names, when supplied, lists the owning functions for each row. "
        "If the view uses entries, each row starts with its explicit selection number followed by the same four fields. "
        "The editor already holds the supplied new name, current revision and menu window.")
SCHEMA = {"type":"object","properties":{"entry":{"type":"integer","minimum":-1}},"required":["entry"],"additionalProperties":False}


def python_fixture(size):
    helpers = {"부분":("slice",["bits<8>","unsigned<3>"],"result<bits<4>,text>",
                     'return ("err","E_RANGE") if b>4 else ("ok",(a>>b)&15)'),
               "부호":("reinterpret",["bits<4>"],"signed<4>","return a-16 if a>=8 else a"),
               "합치기":("concat",["bits<4>","bits<4>"],"bits<8>","return (a<<4)|b"),
               "시작칸":("of",["integer"],"unsigned<3>","assert 0<=a<8\n    return a")}
    for width in range(1,9):
        helpers[f"순환{width}"]=("wrap",["integer"],f"unsigned<{width}>",f"return a % {2**width}")
    parts=[]
    for name,(_,inputs,result,body) in helpers.items():
        params=", ".join(f'{p}: "{t}"' for p,t in zip("ab",inputs))
        parts.append(f'def {name}({params}) -> "{result}":\n    {body}\n')
    parts.append('def 방향읽기(신호,시작):\n    r = 부분(신호,시작)\n    return r if r[0]=="err" else ("ok",부호(r[1]))\n'
                 'def 신호묶기(위,아래):\n    return 합치기(위,아래)\ndef 주함수():\n    return 방향읽기(신호묶기(15,2),시작칸(4))\n')
    for i in range(4,size+1):
        parts.append(f"def extra{i}(n):\n    return 순환{1+i%8}(n)\n")
    source="\n".join(parts)
    tree=ast.parse(source)
    decls={n.name:n for n in tree.body}
    rows=[]
    for fn in tree.body:
        if fn.name in helpers:
            continue
        for node in ast.walk(fn):
            if isinstance(node,ast.Call) and node.func.id in helpers:
                callee=decls[node.func.id]
                rows.append([fn.name,helpers[callee.name][0],[a.annotation.value for a in callee.args.args],callee.returns.value])
    return source,rows


def py_scope(src):
    env={}
    exec(compile(src,"<pad-control>","exec"),env)
    return env


def prepare(work, build_tool=EXE):
    kernel=prepare_binder(work,None,EXE,widths=True)
    views={m:{} for m in MODES}
    data={}
    for task,size in SIZES.items():
        folder=work/task
        folder.mkdir()
        pkg,_=fixture(folder,size)
        base=json.loads(pkg.read_bytes())
        report=checked_locals(pkg,kernel,widths=True)
        rows=[[r["function"]["name"],r["op"],[t["type"] for t in r["operands"]],r["type"]] for r in report["operators"]]
        py,other=python_fixture(size)
        assert sorted(rows)==sorted(other)
        env=py_scope(py)
        for byte in range(256):
            for start in range(8):
                raw=(byte>>start)&15
                want=("err","E_RANGE") if start>4 else ("ok",raw-16 if raw>=8 else raw)
                assert env["방향읽기"](byte,start)==want
        for mode in MODES:
            omni=mode.startswith("omnis")
            entries=rows if omni else other
            revision=base["revision"] if omni else sha256(py.encode()).hexdigest()
            menu=signature_menu(entries,revision,widths=True)
            if omni:
                actual=catalog(pkg,compiler=kernel,widths=True)
                assert actual["window"]==menu["window"] and actual["menu"]==menu["menu"]
            view={"review":revision,**menu,"newName":TARGETS[task][1]}
            if mode.endswith("names"):
                owners=defaultdict(set)
                for fn,op,ins,t in entries:
                    owners[op,tuple(ins),t].add(fn)
                view["names"]=[sorted(owners[op,tuple(ins),t]) for op,ins,t,_ in menu["menu"]]
                if omni:
                    assert catalog(pkg,compiler=kernel,widths=True,owners=True)["names"]==view["names"]
            if mode.endswith("numbered"):
                view=numbered_menu(view)
                if omni:
                    assert catalog(pkg,compiler=kernel,widths=True,numbered=True)["entries"]==view["entries"]
            views[mode][task]=view
        data[task]=pkg,base,py,other

    def verify(mode,answer,task):
        if type(answer) is not dict or set(answer)!={"entry"} or type(answer["entry"]) is not int:
            raise ValueError("Return one integer entry.")
        pkg,base,py,rows=data[task]
        old,new=TARGETS[task]
        view=views[mode][task]
        menu=[r[1:] for r in view["entries"]] if "entries" in view else view["menu"]
        entry=answer["entry"]
        if entry==-1:
            if old is not None:
                raise ValueError("A unique owner can be selected.")
            alternatives={fn for fn,op,ins,t in rows if (op,ins,t)==("wrap",["integer"],"unsigned<3>")}
            assert len(alternatives)>1 and ["wrap",["integer"],"unsigned<3>",len(alternatives)] in menu
            if mode.startswith("omnis"):
                refused=query(pkg,"wrap",["integer"],"unsigned<3>",revision=view["review"],compiler=kernel,widths=True)
                assert refused["status"]=="ambiguous" and len(refused["matches"])>1
            return {"verified":True,"published":False}
        if not 0<=entry<len(menu):
            raise ValueError("Entry is outside this window.")
        op,ins,t,n=menu[entry]
        if n!=1: raise ValueError("This signature has multiple owners.")
        if mode.startswith("omnis"):
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                dest=Path(tmp)/"candidate.ons"
                try:
                    result=catalog(pkg,entry=entry,window=view["window"],rename=new,destination=dest,compiler=kernel,widths=True)
                except ValueError as exc:
                    if " E_ENTRY:" not in str(exc): raise
                    raise ValueError("The default entry cannot be renamed.") from None
                assert result["status"]=="renamed"
                if result["matches"][0]["function"]["name"]!=old: raise ValueError("The selected owner differs from the request.")
                uid=result["matches"][0]["function"]["id"]
                expected=[{**r,"attributes":{**r["attributes"],"name":new}} if r["id"]==uid else r for r in base["nodes"]]
                assert json.loads(dest.read_bytes())["nodes"]==expected
                image=dest.with_suffix(".obc")
                for runner,f in checked_runners(dest,image,build_tool):
                    assert run([runner,"run",f]).decode().strip()=="성공(-1)"
                    if task=="join":
                        assert run([runner,"run",f,new,"--arg","0b1111","--arg","0b0010"]).decode().strip()=="0b11110010"
                    else:
                        assert run([runner,"run",f,new,"--arg","0b11110010","--arg","5"]).decode().strip()=='실패("E_RANGE")'
                revision=result["candidateRevision"]
        else:
            assert signature_menu(rows,sha256(py.encode()).hexdigest(),widths=True)["window"]==view["window"]
            owner,={fn for fn,p,inputs,r in rows if (p,inputs,r)==(op,ins,t)}
            if owner=="주함수": raise ValueError("The default entry cannot be renamed.")
            tree=ast.parse(py)
            for node in ast.walk(tree):
                if isinstance(node,ast.FunctionDef) and node.name==owner: node.name=new
                if isinstance(node,ast.Call) and node.func.id==owner: node.func.id=new
            if old is None or ast.dump(tree)!=ast.dump(ast.parse(py.replace(old,new))):
                raise ValueError("The selected owner differs from the request.")
            src=ast.unparse(tree)
            env=py_scope(src)
            assert env["주함수"]()==("ok",-1)
            assert (env[new](15,2)==242 if task=="join" else env[new](242,5)==("err","E_RANGE"))
            revision=sha256(src.encode()).hexdigest()
        return {"verified":True,"published":True,"revision":revision,"name":new}
    return views,verify,{"pythonValidInputsPerFixture":2048,"functionCounts":SIZES}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"output/bootstrap-widths-0.23/ai/matched-model")
    parser.add_argument("--replay",action="store_true")
    parser.add_argument("--replay-build-tool",type=Path,help="저장된 답을 다시 채점할 때 후보를 컴파일하고 실행할 도구")
    args=parser.parse_args()
    if args.replay_build_tool and not args.replay:
        parser.error("--replay-build-tool은 --replay와 함께 지정하세요.")
    if not args.replay and (args.out/"tasks.jsonl").exists():
        parser.error("새 추론에는 비어 있는 결과 폴더를 지정하세요.")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        trials(args.out,args.replay,prepare=lambda:prepare(Path(tmp),args.replay_build_tool or EXE),tasks=TASKS,modes=MODES,rule=RULE,
               schema=SCHEMA,query_for=lambda m:{"tool":"catalog","view":m.split("-")[1]},
               per_task_view=True,python_source="python_fixture constructs typed bit operations and a matching AST search.",
               condition="User gives no row, function name or id. Two renames and one required abstention. Matching operation menus in both languages.")


if __name__=="__main__":
    main()

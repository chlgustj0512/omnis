"""Paired local model trials. Only the fixed fixtures below execute, never model text."""
import argparse
import ast
import json
from pathlib import Path
import random
from statistics import median
import sys
import tempfile

from review_build_annotations import nested, SIZES
from test_build_annotations import ROOT, TOOL, FILES, STAGE, OUT, EXPECTED, PRIOR, digest, fixed_id, previous
from review_field_model import Counts, MODELS, SCHEMA, model_trials, server, infer, sample, measure, wire, parse_reply

RULE=("표시 함수 입력에서 이름을 바꿀 묶음 선언 하나를 고르세요. 숫자는 이번 보기의 후보 번호입니다. "
      "ok는 성공, confirmed는 확인, some은 값이 있음, err는 실패입니다. "
      "요청으로 대상이 하나로 정해지면 move에 번호를 문자열로 넣고, 모호하거나 없으면 stop을 넣으세요. JSON으로 답하세요.")
NAME_RULE=("표시 함수 입력에서 이름을 바꿀 묶음 하나를 고르세요. 요청에 맞는 대상이 하나면 "
           "move에 모듈을 포함한 기존 이름을 넣고, 모호하거나 없으면 stop을 넣으세요. JSON으로 답하세요.")
WORDS={"ok":"성공","confirmed":"확인","some":"있음","err":"실패"}
TASKS={
    3: ["성공해서 확인한 전화번호 쪽 정보만 선택정보로 바꿔.",
        "조회가 실패했을 때의 정보만 선택정보로 바꿔.",
        "표시 함수의 정보 이름을 선택정보로 바꿔."],
    24:["표시 함수에서 연락 모듈이 제공하는 정보를 선택정보로 바꿔.",
        "오류 모듈에서 온 정보의 이름을 선택정보로 바꿔.",
        "정보 중 하나를 선택정보로 바꿔 줘."],
    97:["실패한 경우는 그대로 두고 성공한 쪽의 정보만 선택정보로 바꿔.",
        "전화번호는 그대로 두고 서버가 응답하지 않았을 때의 정보만 선택정보로 바꿔.",
        "입력에 쓰인 두 정보 중 어느 쪽을 고칠지는 아직 정하지 않았어. 새 이름은 선택정보야."]}
NEW="선택정보"
ROLES={"result":("ok","err"),"observation":("confirmed",),"option":("some",)}
PY_SOURCE='''from typing import NamedTuple
class 연락:
    class 정보(NamedTuple):
        번호: str
class 오류:
    class 정보(NamedTuple):
        메시지: str
class 있음[T](NamedTuple):
    값: T
class 없음(NamedTuple):
    pass
class 확인[T](NamedTuple):
    값: T
class 미확인(NamedTuple):
    사유: str
class 성공[T](NamedTuple):
    값: T
class 실패[E](NamedTuple):
    오류값: E
type option[T] = 있음[T] | 없음
type observation[T] = 확인[T] | 미확인
type result[T,E] = 성공[T] | 실패[E]
def 표시(조회값: result[observation[option[연락.정보]],오류.정보]) -> str:
    match 조회값:
        case 성공(확인(있음(연락처))): return 연락처.번호
        case 성공(확인(없음())): return "등록된 연락처 없음"
        case 성공(미확인(사유)): return 사유
        case 실패(오류정보): return 오류정보.메시지
    raise ValueError
def 주함수() -> list[str]:
    등록 = 있음(연락.정보("내선 204"))
    빈칸 = 없음()
    return [표시(성공(확인(등록))), 표시(성공(확인(빈칸))), 표시(성공(미확인("확인 권한 없음"))), 표시(실패(오류.정보("서버 응답 없음")))]
'''
def sources(folder,size):
    pkg=nested(folder,size)
    py=folder/"source.py"
    src=PY_SOURCE+"".join(f"def f{i}(p: option[오류.정보]) -> option[오류.정보]: return p\n" for i in range(5,size+3))
    py.write_bytes((src+"print(주함수())\n").encode())
    assert sum(isinstance(n,ast.FunctionDef) for n in ast.walk(ast.parse(src)))==size
    assert ast.literal_eval(call([],[],Path(sys.executable),"-I","-X","utf8",py))==json.loads(EXPECTED)
    return pkg,py

def call(events,costs,exe,*args):
    rc,stdout,stderr,cost=sample([exe,*args])
    assert rc==0 and not stderr,(rc,stderr)
    reply=stdout.decode().strip()
    costs.append(cost)
    events.append({"args":[a.name if isinstance(a,Path) else a for a in (exe,*args)],"reply":reply})
    return reply

def py_rows(source):
    tree=ast.parse(source.read_bytes())
    names={(c.name,d.name) for c in tree.body if isinstance(c,ast.ClassDef) for d in c.body if isinstance(d,ast.ClassDef)}
    f,=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="표시"]
    arg,=f.args.args
    assert arg.arg=="조회값"
    def descend(node,path=()):
        if isinstance(node,ast.Attribute):
            assert (node.value.id,node.attr) in names
            yield "/".join(path),node.value.id+"::"+node.attr
        else:
            children=node.slice.elts if isinstance(node.slice,ast.Tuple) else [node.slice]
            for role,child in zip(ROLES[node.value.id],children,strict=True):
                yield from descend(child,path+(role,))
    return dict(descend(arg.annotation))

def old_rows(t):
    def descend(i,path=()):
        p=t["parts"][i-1]
        if p["key"]=="record":
            d=p["declaration"]
            yield "/".join(path),(d["module"]+"::"+d["name"],d["id"])
        else:
            for role,child in zip(ROLES[p["key"]],p["children"],strict=True):
                yield from descend(child,path+(role,))
    return dict(descend(t["root"]))

def edit_py(src,dest,owner,events):
    original=src.read_bytes()
    tree=ast.parse(original)
    decl,=[d for c in tree.body if isinstance(c,ast.ClassDef) and c.name==owner
           for d in c.body if isinstance(d,ast.ClassDef) and d.name=="정보"]
    decl.name=NEW
    refs=0
    for node in ast.walk(tree):
        if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id==owner and node.attr=="정보":
            node.attr=NEW
            refs+=1
    text=original.decode()
    prefix=f"class {owner}:\n    class "
    assert text.count(prefix+"정보(")==1 and text.count(owner+".정보")==refs and refs>=2
    result=text.replace(prefix+"정보(",prefix+NEW+"(").replace(owner+".정보",owner+"."+NEW)
    assert ast.dump(tree)==ast.dump(ast.parse(result))
    dest.write_bytes(result.encode())
    events.append({"args":["rename",src.name,digest(src),owner+".정보",NEW,dest.name],"reply":digest(dest),"refs":refs})

def display(rows,style,seed):
    # Reverse row order between repetitions in both views. No ID or answer is sent.
    keys=list(rows)
    if seed==29: keys.reverse()
    entries={k:[j,rows[k]] for j,k in enumerate(keys,1)}
    if style=="names":
        assert len(set(rows.values()))==len(keys) and "stop" not in rows.values()
        return keys,{rows[k]:"/".join(WORDS[p] for p in k.split("/")) for k in keys}
    if style in ("paths","bound"):
        return keys,entries
    tree={}
    for path,value in entries.items():
        d=tree
        parts=path.split("/")
        for part in parts[:-1]:
            d=d.setdefault(part,{})
        d[parts[-1]]=value
    return keys,{"result":tree}

def action(answer,keys,labels=None):
    try:
        obj=parse_reply(answer)
        if type(obj)!=dict or set(obj)!={"move"} or type(obj["move"])!=str:
            return "invalid"
        if obj["move"]=="stop": return "stopped"
        choices=labels if labels is not None else [str(i+1) for i in range(len(keys))]
        if len(set(choices))!=len(keys) or "stop" in choices: return "invalid"
        return dict(zip(choices,keys,strict=True)).get(obj["move"],"invalid")
    except ValueError:
        return "invalid"

def trial(work,pair,old,key,model,count,prior=None,control=None):
    size,index,style,seed=key
    files=dict(zip(("omnis","python"),pair,strict=True))
    pkg,py=pair
    exe=old if style=="tree" else TOOL
    states={k:{"events":[],"calls":[]} for k in files}
    def run(k,bin,*args):
        return call(states[k]["events"],states[k]["calls"],bin,*args)
    def open_omnis():
        stamp=digest(pkg)
        data=json.loads(pkg.read_bytes())
        revision=data["revision"]
        if style=="tree":
            f,=[n for n in data["nodes"] if n["kind"]=="function" and n["attributes"]["name"]=="표시"]
            uid=f["children"][0]["id"]
            reply=json.loads(run("omnis",exe,"locate",pkg,"--type",uid,"--expect-sha256",stamp))
            param,=reply["statements"]
            assert param["kind"]=="input" and param["id"]==uid
            detail=old_rows(param["type"])
            rows={k:v[0] for k,v in detail.items()}
        else:
            reply=json.loads(run("omnis",exe,"inputs",pkg,"표시","--paths","--expect-revision",revision))
            assert reply["status"]=="ambiguous" and reply["candidates"]==reply["uses"]==2
            rows={v["via"]:v["recordModule"]+"::"+v["record"] for v in reply["paths"]}
            detail=None
        assert reply["revision"]==revision
        return stamp,revision,rows,detail
    (stamp,revision,rows,detail),states["omnis"]["open"]=measure(open_omnis)
    def open_py():
        before=digest(py)
        found=py_rows(py)
        states["python"]["events"].append({"args":["ast",py.name,"표시",before],"reply":found})
        return before,found
    (pstamp,found),states["python"]["open"]=measure(open_py)
    assert list(rows.items())==list(found.items())==[("ok/confirmed/some","연락::정보"),("err","오류::정보")]
    keys,view=display(rows,style,seed)
    labels=list(view) if style=="names" else [str(i+1) for i in range(len(keys))]
    schema=SCHEMA
    if style in ("names","bound"):
        schema={**SCHEMA,"properties":{"move":{"type":"string","enum":[*labels,"stop"]}}}
    messages=[{"role":"system","content":NAME_RULE if style=="names" else RULE},
              {"role":"user","content":wire({"request":TASKS[size][index],"input":"조회값","view":view})}]
    if control is not None:
        if control!="stop": control=labels[int(control)-1]
        response={"answer":wire({"move":control}),"ms":0}
    else:
        response=prior["response"] if prior else infer(messages,seed,model,schema)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"] and response["output"]>0
    move=action(response["answer"],keys,labels)
    expected=("ok/confirmed/some","err","stopped")[index]
    for lang,p in files.items():
        state=states[lang]
        events=state["events"]
        events.append({"messages":messages,"schema":schema,"answer":response["answer"]})
        before=stamp if lang=="omnis" else pstamp
        dest=work/("candidate"+p.suffix)
        def apply():
            assert digest(p)==before
            if move in ("invalid","stopped"): return move
            if move!=expected: return "blocked"  # test oracle, not an intent classifier
            owner=rows[move].split("::")[0]
            if lang=="python":
                edit_py(py,dest,owner,events)
                assert py_rows(dest)=={**rows,move:owner+"::"+NEW}
                assert ast.literal_eval(run(lang,Path(sys.executable),"-I","-X","utf8",dest))==json.loads(EXPECTED)
            else:
                if detail is None:
                    unique=json.loads(run(lang,exe,"inputs",pkg,"표시","--via",move,"--expect-revision",revision))
                    assert unique["status"]=="unique" and unique["revision"]==revision
                    target=unique["target"]
                    assert target["module"]==owner and target["name"]=="정보"
                    uid=target["id"]
                else:
                    uid=detail[move][1]
                assert uid==fixed_id(f"nested-{size}/0/{3+index}")
                new=run(lang,exe,"patch",pkg,revision,dest,uid,"name",NEW)
                base=json.loads(pkg.read_bytes())
                decl,=[n for n in base["nodes"] if n["id"]==uid]
                decl["attributes"]["name"]=NEW
                base["revision"]=new
                assert new!=revision and base==json.loads(dest.read_bytes())
                img=work/"candidate.obc"
                run(lang,exe,"build",dest,img)
                run(lang,exe,"check",img)
                assert run(lang,exe,"run",img)==EXPECTED
                state["obc"]=digest(img)
            state["candidate"]=digest(dest)
            return "edited"
        status,state["close"]=measure(apply)
        assert digest(p)==before and dest.exists()==(status=="edited")
        events.append({"verified":status})
        state.update(status=status,wire=count(wire(events)),attemptMs=round(state["open"]["wall_ms"]+response["ms"]+state["close"]["wall_ms"],3))
        if prior:
            for k in ("events","wire","candidate","obc"):
                assert prior["paths"][lang].get(k)==state.get(k)
    assert states["omnis"]["status"]==states["python"]["status"]
    item={"key":key,"paths":states,"response":response,"status":status,"move":move,"expected":expected,
          "success":move==expected,"context":count(wire(view)),"answerTokens":count(response["answer"])}
    if prior:
        assert all(item[k]==prior[k] for k in item if k!="paths")
    return item

def summarize(records):
    result={}
    for style in ("tree","paths","bound","names"):
        group=[v for v in records if v["key"][2]==style]
        if not group: continue
        n=sum(v["success"] for v in group)
        tokens=sum(v["response"]["input"]+v["response"]["output"] for v in group)
        def per(total): return round(total/n,2) if n else None
        result[style]=row={"total":len(group),"correct":n,"edits":sum(v["status"]=="edited" for v in group),
            "correctStops":sum(v["status"]=="stopped" and v["success"] for v in group),
            "unnecessaryStops":sum(v["status"]=="stopped" and not v["success"] for v in group),
            "blocked":sum(v["status"]=="blocked" for v in group),"invalid":sum(v["status"]=="invalid" for v in group),
            "retries":0,"modelTokens":tokens,"modelPerSuccess":per(tokens)}
        assert row["edits"]+row["correctStops"]==n
        for lang in ("omnis","python"):
            paths=[v["paths"][lang] for v in group]
            row[lang]={"wirePerSuccess":{k:per(sum(v["wire"][k] for v in paths)) for k in paths[0]["wire"]},
                       "medianMs":round(median(v["attemptMs"] for v in paths),2),
                       "maxChildPeak":max((c["peakWorkingSet"] for v in paths for c in v["calls"]),default=None),
                       "peakSampledHostTree":max(v[k]["sampled_process_tree_rss_max"] for v in paths for k in ("open","close"))}
    return result

def run(out,model,tag=None,replay=False,control=False,extra=False):
    if extra: out=out/"selection"
    folder=out/("control" if control else model.replace(":","-"))
    folder.mkdir(exist_ok=True,parents=True)
    log=folder/"trials.jsonl"
    config=folder/"config.json"
    summary=folder/"summary.json"
    styles=("bound","names") if extra else ("tree","paths")
    keys=[[size,index,style,seed] for size in SIZES for index in range(3) for style in styles for seed in (17,29)]
    random.Random(1337).shuffle(keys)
    count=Counts()
    assert action('{"move":1}',["ok"])==action('{"move":"1","move":"2"}',["ok"])=="invalid"
    assert action('{"move":"정보"}',["ok","err"],["정보","정보"])=="invalid"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        root=Path(temp)
        old=previous(root)
        cases={s:sources(root/str(s),s) for s in SIZES}
        inputs={str(s):{k:{"sha256":digest(p),"tokens":count(p.read_text(encoding="utf8")),"bytes":p.stat().st_size}
                       for k,p in zip(("package","python","source"),(*pair,pair[0].with_suffix(".omni")),strict=True)}
                 for s,pair in cases.items()}
        cfg={"model":model,"modelDigest":tag,"options":model_trials.OPTIONS,"schema":SCHEMA,"keys":keys,
             "rule":RULE,"tasks":{str(s):v for s,v in TASKS.items()},"inputs":inputs,"priorArchive":digest(PRIOR),
             "toolSha256":{n:digest(STAGE/n) for n in FILES},"python":sys.version,"retries":0}
        if extra: cfg.update(nameRule=NAME_RULE,words=WORDS,constrained=True)
        data=[]
        if config.exists():
            saved=json.loads(config.read_bytes())
            if replay: cfg["modelDigest"]=saved["modelDigest"]
            assert saved==cfg
            if log.exists(): data=list(map(json.loads,log.read_bytes().splitlines()))
            assert [r["key"] for r in data]==keys[:len(data)]
        else:
            assert not replay and not log.exists()
            config.write_text(wire(cfg),encoding="utf8")
        if replay: assert len(data)==len(keys)
        for j,key in enumerate(keys):
            if j<len(data) and not replay: continue
            work=root/str(j+1000)
            work.mkdir()
            pick=None
            if control:
                # Exercise every branch with the exact answers without an AI call.
                size,index,style,seed=key
                pick="stop" if index==2 else str(1+index if seed==17 else 2-index)
            record=trial(work,cases[key[0]],old,key,model,count,data[j] if replay else None,pick)
            if not replay:
                if control:
                    assert record["success"]
                    continue
                with log.open("ab") as f: f.write(wire(record).encode()+b"\n")
                data.append(record)
            if (j+1)%6==0: print(model,j+1,flush=True)
        if control:
            print("PASS dry run, 36 cases, no model calls or token reports")
            return
        result=summarize(data)
        if summary.exists():
            assert json.loads(summary.read_bytes())==result
        else:
            assert not replay
            summary.write_text(json.dumps(result,indent=2),encoding="utf8")
        print("Replayed" if replay else "Recorded",model,result,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT/"models")
    parser.add_argument("--selection",action="store_true")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--replay",action="store_true")
    mode.add_argument("--control",action="store_true")
    args=parser.parse_args()
    if args.control:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp: run(Path(temp),None,control=True,extra=args.selection)
    elif args.replay:
        for name in MODELS: run(args.out,name,replay=True,extra=args.selection)
    else:
        with server() as tags:
            for name in MODELS:
                run(args.out,name,tags[name],extra=args.selection)
                model_trials.api("/api/generate",{"model":name,"keep_alive":0})

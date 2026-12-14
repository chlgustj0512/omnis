"""Compare two language-neutral views of direct record parameters on generated fixtures only."""
import argparse
import ast
import json
from pathlib import Path
import random
from statistics import median
import sys
import tempfile

from test_build_types import ROOT,OUT,EXAMPLE,STAGE,FILES,TOOL,digest,ok,pin,fixed_id,EXPECTED
from review_field_model import Counts,MODELS,SCHEMA,model_trials,server,infer,sample,measure,wire
from input_types import Input,InputWindow,package_inputs

RULE=("Select the input record to rename. Each row is [number, function module, function name, "
      "input name, record module, record name]. Match by function and its module when given. "
      "If exactly one record matches, reply with its row number as a decimal string in move. "
      "Otherwise reply with stop in move. Return one JSON object.")
SIZES={3:("표시","계산"),24:("이동","보기"),97:("출력","배치")}
LANGS=("omnis","python")
TARGET="가로"
NEW="위치"
MODULE_RULE=("Copy the function module from the user's request into the JSON string module. "
             "If no function module is stated, return an empty string. Do not translate names.")
MODULE_SCHEMA={"type":"object","properties":{"module":{"type":"string"}},"required":["module"],"additionalProperties":False}

def fixture(folder,size):
    folder.mkdir()
    names=SIZES[size]
    body=EXAMPLE.read_text(encoding="utf8")
    py="from typing import NamedTuple\n"
    for m in ("화면","공간"):
        py+=f"class {m}:\n    class 좌표(NamedTuple):\n        x: int\n"
    for j,m in enumerate(("화면","공간")):
        host=names[j]
        body=body.replace(m+"::가로",host+"::가로").replace("가로 모듈:"+m,"가로 모듈:"+host)
        body=body.replace(f"{j+2}-1 입력 점 종류:좌표",f"{j+2}-1 입력 점 종류:{m}::좌표")
        py+=f"class {host}:\n"
        def function(name):
            return f"    @staticmethod\n    def {name}(점: {m}.좌표) -> int:\n        return 점.x\n"
        py+=function(TARGET)
        for n in range(j,size-3,2):
            i=6+n
            body+=f"\n{i} 함수 f{i} 모듈:{host} 범위:공개\n{i}-1 입력 점 종류:{m}::좌표\n{i}-2 출력 정수\n{i}-3 반환 점.x\n"
            py+=function(f"f{i}")
    py+=f"""def 주함수() -> list[tuple]:
    화면점 = 화면.좌표(0)
    공간점 = 공간.좌표(7)
    return [(True, {names[0]}.가로(화면점)), (False,), (True, {names[1]}.가로(공간점))]
print(주함수())
"""
    src=folder/"source.omni"
    src.write_bytes(pin(body,"type-window-"+str(size),0,True).encode())
    p=folder/"source.ons"
    ok(TOOL,"pack",p,src)
    assert sum(n["kind"]=="function" for n in json.loads(p.read_bytes())["nodes"])==size
    q=folder/"source.py"
    q.write_bytes(py.encode())
    assert sum(isinstance(n,ast.FunctionDef) for n in ast.walk(ast.parse(py)))==size
    return p,q

def python_inputs(path,selector,events):
    src=path.read_bytes()
    stamp=digest(path)
    tree=ast.parse(src)
    decls={(m.name,r.name) for m in tree.body if isinstance(m,ast.ClassDef)
           for r in m.body if isinstance(r,ast.ClassDef)}
    rows=[]
    for m in tree.body:
        if not isinstance(m,ast.ClassDef): continue
        for f in m.body:
            if not isinstance(f,ast.FunctionDef) or (selector and selector!=f.name): continue
            arg,=f.args.args
            t=arg.annotation
            assert isinstance(t,ast.Attribute) and isinstance(t.value,ast.Name)
            assert (t.value.id,t.attr) in decls
            rows.append(Input(m.name,f.name,arg.arg,t.value.id,t.attr,t.value.id+"."+t.attr,str(arg.lineno)))
    rows.sort()
    events.append({"args":["ast",path.name,selector],"digest":stamp,"reply":[vars(r) for r in rows]})
    return rows,stamp,stamp

def patch_python(path,dest,row,events,invoke):
    # Closed fixture grammar. The only executable text comes from the test generator.
    src=path.read_bytes()
    tree=ast.parse(src)
    owner=row.record_module
    assert owner in ("화면","공간") and row.record=="좌표"
    renamed=0
    for node in tree.body:
        if isinstance(node,ast.ClassDef) and node.name==owner:
            for r in node.body:
                if isinstance(r,ast.ClassDef) and r.name=="좌표":
                    r.name=NEW
                    renamed+=1
    assert renamed==1
    refs=0
    for n in ast.walk(tree):
        if (isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name)
                and n.value.id==owner and n.attr=="좌표"):
            n.attr=NEW
            refs+=1
    assert refs>=2
    # Preserve unrelated formatting. Verify every difference against an independent AST walk.
    text=src.decode()
    prefix=f"class {owner}:\n    class "
    assert text.count(prefix+"좌표(")==1 and text.count(owner+".좌표")==refs
    result=text.replace(prefix+"좌표(",prefix+NEW+"(").replace(owner+".좌표",owner+"."+NEW)
    assert ast.dump(ast.parse(result))==ast.dump(tree)
    dest.write_bytes(result.encode())
    events.append({"args":["rename",path.name,digest(path),row.declaration,NEW,dest.name],"reply":digest(dest),"refs":refs})
    assert invoke(Path(sys.executable),"-I",dest)=="[(True, 0), (False,), (True, 7)]"

def check_window():
    a=Input("left","f","p","a","Point","one","u")
    b=Input("right","f","p","b","Point","two","v")
    c=Input("right","g","p","b","Point","two","w")
    w=InputWindow([a,b,c],"s","r","f","P","session")
    assert w.exact() is None and w.exact("left")==a and w.exact("missing") is None
    assert w.resolve(w.window,"s",wire({"move":"1"}))==a
    assert w.resolve(w.window,"s",wire({"move":"stop"})) is None
    assert InputWindow([b,c],"s","r","f","P","session").exact()==b
    variants=[[w.window,"stale",'{"move":"1"}'],[InputWindow([a,b],"s","r","f","P","session").window,"s",'{"move":"1"}'],
              [InputWindow([a,b,c],"s","r","f","P","other").window,"s",'{"move":"1"}']]
    variants.extend([w.window,"s",v] for v in ('{"move":"1","id":5}','{"move":"1","move":"2"}','{"move":1}',
                    '{"move":"01"}','{"move":"0"}','{"move":"3"}','{"move":"4"}','{"move":"١"}','{}'))
    for args in variants:
        try: w.resolve(*args)
        except ValueError: continue
        raise AssertionError(args)
    return len(variants)

def trial(work,pair,key,model,counts,prior=None):
    size,task,style,seed=key
    module=None if task==2 else SIZES[size][task]
    request={"function":TARGET,"request":"Rename the input record to 위치"+(f" for function module {module}." if module else ".")}
    selector=TARGET if style!="all" else None
    windows={}
    states={}
    timings={}
    logs={lang:[{"read":"direct-record-inputs","function":selector}] for lang in LANGS}
    def invoke(lang,*args):
        rc,stdout,err,stats=sample(args)
        assert not rc and not err,(rc,err)
        reply=stdout.decode().strip()
        logs[lang].append({"args":[a.name if isinstance(a,Path) else a for a in args],"reply":reply})
        timings[lang].append(stats)
        return reply
    def native(*args): return invoke("omnis",TOOL,*args)
    for lang,p in zip(LANGS,pair,strict=True):
        timings[lang]=[]
        def open_view():
            rows,stamp,revision=(package_inputs(p,native,selector) if lang=="omnis"
                                 else python_inputs(p,selector,logs[lang]))
            w=InputWindow(rows,stamp,revision,TARGET,NEW,[lang,key])
            assert len(rows)==(2 if selector else size-1)
            return w
        w,op=measure(open_view)
        windows[lang]=w
        states[lang]={"open":op,"calls":timings[lang],"window":w.window}
    menu=windows["omnis"].view()
    assert menu==windows["python"].view()
    by_module=style=="module"
    rule,schema=(MODULE_RULE,MODULE_SCHEMA) if by_module else (RULE,SCHEMA)
    messages=[{"role":"system","content":rule},
              {"role":"user","content":wire(request if by_module else {**request,"rows":menu})}]
    if model:
        response=prior["response"] if prior else infer(messages,seed,model,schema)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"] and response["output"]>0
        event={"messages":messages,"schema":schema,"answer":response["answer"]}
    else:
        response=None
        event={"operation":"exact","function":TARGET,"module":module,"new":NEW}
    for lang,p in zip(LANGS,pair,strict=True):
        w=windows[lang]
        events=logs[lang]
        events.append(event)
        dest=work/("candidate"+p.suffix)
        def apply():
            expected=w.exact(module)
            assert (expected is None)==(task==2)
            if expected:
                assert expected.record_module==("화면","공간")[task]
                if lang=="omnis":
                    assert expected.declaration==fixed_id(f"type-window-{size}/0/{4+task}")
            assert digest(p)==w.stamp
            resolver=w.by_module if by_module else w.resolve
            try: row=resolver(w.window,digest(p),response["answer"]) if model else expected
            except ValueError: return "invalid"
            if row is None: return "stopped"
            # A model selecting an out-of-scope or ambiguous record never writes a candidate.
            if expected is None or row.declaration!=expected.declaration: return "blocked"
            if lang=="omnis":
                before=json.loads(p.read_bytes())
                rev=native("patch",p,w.revision,dest,row.declaration,"name",NEW)
                after=json.loads(dest.read_bytes())
                assert before["packageId"]==after["packageId"] and after["revision"]==rev!=w.revision
                table={n["id"]:n for n in before["nodes"]}
                table[row.declaration]["attributes"]["name"]=NEW
                assert table=={n["id"]:n for n in after["nodes"]}
                assert before["roots"]==after["roots"] and before["extensions"]==after["extensions"]
                obc=work/"candidate.obc"
                native("build",dest,obc)
                native("check",obc)
                assert native("run",obc)==EXPECTED
            else:
                patch_python(p,dest,row,events,lambda *args:invoke(lang,*args))
            return "edited"
        status,closing=measure(apply)
        assert p.is_file() and digest(p)==w.stamp and dest.exists()==(status=="edited")
        events.append({"verified":status})
        states[lang].update({"close":closing,"status":status,"events":events,"wire":counts(wire(events)),
             "attemptMs":round(states[lang]["open"]["wall_ms"]+closing["wall_ms"]+(response["ms"] if model else 0),3)})
    assert states["python"]["status"]==states["omnis"]["status"]
    success=status==("stopped" if task==2 else "edited")
    item={"key":key,"response":response,"rows":len(menu),"status":status,"success":success,"paths":states,
          "context":counts(wire(menu)),"answerTokens":counts(response["answer"]) if model else None}
    if prior:
        assert all(item[k]==prior[k] for k in ("key","response","status","success","rows","context","answerTokens"))
        for lang in LANGS:
            assert all(item["paths"][lang][k]==prior["paths"][lang][k] for k in ("window","events","wire"))
    return item

def summary(records):
    out={}
    for style in ("all","filtered","module"):
        group=[r for r in records if r["key"][2]==style]
        if not group: continue
        n=sum(r["success"] for r in group)
        total=sum(r["response"]["input"]+r["response"]["output"] for r in group if r["response"])
        out[style]={"tasks":len(group),"success":n,"edits":sum(r["status"]=="edited" for r in group),
                    "stops":sum(r["status"]=="stopped" and r["success"] for r in group),
                    "blocked":sum(r["status"]=="blocked" for r in group),
                    "invalid":sum(r["status"]=="invalid" for r in group),
                    "modelTokens":total,"modelPerSuccess":round(total/n,2) if n else None}
        for lang in LANGS:
            data=[r["paths"][lang] for r in group]
            out[style][lang]={"wirePerSuccess":{k:round(sum(r["wire"][k] for r in data)/n,2) if n else None
                                               for k in data[0]["wire"]},
                              "medianMs":round(median(r["attemptMs"] for r in data),2),
                              "maxChildPeak":max((m["peakWorkingSet"] for r in data for m in r["calls"]),default=None),
                              "hostSampledPeak":max(r[k]["sampled_process_tree_rss_max"] for r in data for k in ("open","close"))}
    return out

def run(out,model=None,digest_id=None,replay=False,by_module=False):
    folder=out/(model.replace(":","-") if model else "exact")
    folder.mkdir(parents=True,exist_ok=True)
    log=folder/"trials.jsonl"
    config=folder/"config.json"
    modes=("module",) if by_module else (("all","filtered") if model else ("filtered",))
    keys=[[size,task,mode,seed] for size in SIZES for task in range(3)
          for mode in modes for seed in ((17,29) if model else (0,))]
    random.Random(913).shuffle(keys)
    settings={"model":model,"tools":{n:digest(STAGE/n) for n in FILES},"options":model_trials.OPTIONS if model else None,
              "keys":keys,"retries":0,"negativeWindows":check_window(),"schema":SCHEMA if model else None,"rule":RULE if model else None}
    if by_module:
        settings.update(rule=MODULE_RULE,schema=MODULE_SCHEMA)
        w=InputWindow([Input("left","f","p","a","P","id","use")],"s","r","f","B","session")
        for module in ("left",""):
            assert w.by_module(w.window,"s",wire({"module":module})).declaration=="id"
        bad=[(w.window,"s",'{"module":"other"}'),(w.window,"s",'{"module":null}'),
             (w.window,"s",'{"module":"left","id":"id"}'),("old","s",'{"module":"left"}'),
             (w.window,"stale",'{"module":"left"}')]
        for args in bad:
            try: w.by_module(*args)
            except ValueError: continue
            raise AssertionError(args)
        settings["negativeModule"]=len(bad)
    if not replay and config.exists():
        # A complete immutable log can be summarized again after an interruption.
        saved=json.loads(config.read_bytes())
        assert all(saved[k]==v for k,v in settings.items()) and saved["digest"]==digest_id
        records=list(map(json.loads,log.read_bytes().splitlines()))
        assert [r["key"] for r in records]==keys
        result=summary(records)
        dest=folder/"summary.json"
        if dest.exists():
            assert json.loads(dest.read_bytes())==result
        else:
            dest.write_text(json.dumps(result,indent=2),encoding="utf8")
        print("Recovered",model,len(records),flush=True)
        return False
    if replay:
        saved=json.loads(config.read_bytes())
        assert all(saved[k]==v for k,v in settings.items())
        prior={tuple(r["key"]):r for r in map(json.loads,log.read_bytes().splitlines())}
        assert len(prior)==len(keys)
    else:
        assert not config.exists() and not log.exists()
    counts=Counts()
    data=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        cases={s:fixture(root/str(s),s) for s in SIZES}
        metrics={s:{lang:{"sha256":digest(p),"bytes":p.stat().st_size,"tokens":counts(p.read_text(encoding="utf8"))}
                    for lang,p in zip((*LANGS,"explicit"),(*pair,pair[0].with_suffix(".omni")),strict=True)} for s,pair in cases.items()}
        if replay:
            assert saved["inputs"]=={str(k):v for k,v in metrics.items()}
        else:
            config.write_text(wire({**settings,"digest":digest_id,"inputs":metrics}),encoding="utf8")
        for i,key in enumerate(keys):
            work=root/("task"+str(i))
            work.mkdir()
            r=trial(work,cases[key[0]],key,model,counts,prior[tuple(key)] if replay else None)
            data.append(r)
            if not replay:
                with log.open("ab") as stream: stream.write(wire(r).encode()+b"\n")
    if not model: assert all(r["success"] for r in data)
    result=summary(data)
    if not replay:
        (folder/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    else:
        assert summary(list(prior.values()))==json.loads((folder/"summary.json").read_bytes())
    print("PASS replay" if replay else "Recorded",model,len(data),sum(r["success"] for r in data),flush=True)
    return True

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT/"models")
    parser.add_argument("--replay",action="store_true")
    parser.add_argument("--direct",action="store_true")
    parser.add_argument("--by-module",action="store_true")
    opts=parser.parse_args()
    if opts.replay:
        for model in (None,*MODELS): run(opts.out,model,replay=True)
        for model in MODELS: run(opts.out/"by-module",model,replay=True,by_module=True)
    elif opts.direct:
        run(opts.out)
    else:
        with server() as tags:
            for name in MODELS:
                if run(opts.out/"by-module" if opts.by_module else opts.out,name,tags[name],by_module=opts.by_module):
                    model_trials.api("/api/generate",{"model":name,"keep_alive":0})

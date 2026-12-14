"""Restricted editor. No filesystem arguments, task labels or expected answers reach the model."""
from project_market import ROOT,EXE,BEFORE,OUT,MODELS,model_trials,digest,wire,key,read,json,Path,checked,pin,label
from trial_list_edit import server,infer,random,unique
from time import perf_counter
from copy import deepcopy
import re, subprocess
BASE=OUT/"unseen"
ARMS=("names","callers")
SEED=17
TURNS=4
ATTEMPTS=2
RULE="""옴니스 편집기에서 요청대로 정수 목록의 한 칸을 고쳐. 응답마다 도구 하나를 JSON으로 호출해. 총 4회, 그중 edit 최대 2회.
list는 편집 가능한 대상과 현재 목록을 조회해. source는 사용처가 적힌 프로그램을 읽어. 먼저 list로 대상을 확인하고 사용처 정보가 더 필요하면 source로 찾아.
edit는 조회한 target(별명::함수명), old(현재 정수), new(새 정수), at(1부터 세는 칸 번호)을 써. 첫 저장이 최종이야. 요청이 모호하면 ask로 보류해.
list, source, ask는 tool만 써."""
SCHEMA={"type":"object","properties":{"tool":{"type":"string","enum":["list","source","edit","ask"]},
        "target":{"type":"string"},"old":{"type":"integer"},"new":{"type":"integer"},"at":{"type":"integer"}},
        "required":["tool"],"additionalProperties":False}

def parse(raw):
    try:
        v=json.loads(raw,object_pairs_hook=unique)
        if type(v)!=dict:return
        if v.get("tool")in ("list","source","ask"):return {"tool":v["tool"]}
        if v.get("tool")!="edit" or set(v)!={"tool","target","old","new","at"}:return
        if type(v["target"])!=str or any(type(v[k])!=int or abs(v[k])>10**9 for k in ("old","new","at")):return
        return v
    except (ValueError,TypeError,RecursionError):return

def files(p):
    return {f.name:digest(f)for f in sorted(p.iterdir())if f.is_file()}

def fixture(p,uid,names,roles,func,values):
    """Twin providers, public observations of each list, and a symmetric aggregate."""
    p.mkdir()
    args=[];code=[]
    for i,((alias,role),nums) in enumerate(zip(zip(names,roles),values),1):
        pkg=p/f"unit{i}.ons"
        text=f"1 함수 {func} 모듈:자료 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 "+wire(nums)
        src=pkg.with_suffix(".omni")
        src.write_bytes(pin(text,uid+"/"+str(i),1,True).encode())
        checked(BEFORE,"pack",pkg,src)
        args.extend([pkg,"자료",alias])
        code.append(f"{i} 함수 {role} 모듈:앱 범위:공개\n{i}-1 출력 목록<정수>\n{i}-2 반환 {alias}::{func}()")
    checked(BEFORE,"lock",p/"omnis.lock",*args)
    code.extend(["3 함수 주함수 모듈:앱 범위:공개","3-1 출력 정수","3-2 변수 총계 종류:정수 값:0"])
    for j,role in enumerate(roles,3):
        code.extend([f"3-{j} 반복 방식:각각 모음:{role}() 이름:항목{j}",f"3-{j}-1 바꾸기 대상:총계 값:총계+항목{j}"])
    (p/"program.omni").write_bytes(("\n".join(code)+"\n3-5 반환 총계\n").encode())
    for name,expected in zip([*roles,"주함수"],[*values,sum(map(sum,values))]):
        assert json.loads(checked(BEFORE,"go",inputs(p)[0],"앱::"+name,*inputs(p)[1:]).stdout)==expected

def inputs(p):
    return [p/"program.omni","--lock",p/"omnis.lock","--library",p/"unit1.ons","--library",p/"unit2.ons"]

def references(code):
    # This fixture grammar has exactly one direct call per public list accessor.
    roots={k:v for k,v in re.findall(r"(?m)^(\d+) 함수 (\w+) ",code)}
    return {ref:roots[line]for line,ref in re.findall(r"(?m)^(\d+)-2 반환 (\w+::\w+)\(\)$",code)}

class Editor:
    def __init__(self,p,arm,w):
        self.p=p;self.arm=arm;self.w=w;self.refs={};self.log=[];self.session=None
        self.snapshot=files(p)
    def cli(self,*args):
        start=perf_counter()
        proc=subprocess.run([EXE,*map(str,args)],capture_output=True,timeout=20)
        self.log.append(dict(command=args[0],rc=proc.returncode,ms=round((perf_counter()-start)*1000,3)))
        if proc.returncode:
            err=proc.stderr.decode()
            match=re.search(r"\] (E_[A-Z_]+):",err)
            if match and proc.returncode==2 and args[0]=="preview-items":return {"error":match[1]}
            raise RuntimeError((args[0],err))
        return json.loads(proc.stdout)if proc.stdout.strip()and args[0]!="build"else None
    def apply(self,v):
        mode=v["tool"]
        args=inputs(self.p)
        if files(self.p)!=self.snapshot:return dict(error="E_SNAPSHOT")
        if mode=="source":return dict(program=args[0].read_text(encoding="utf8"))
        if mode=="list":
            catalog=self.cli("items",*args)
            if self.session and self.session!=catalog["session"]:return dict(error="E_SNAPSHOT")
            self.session=catalog["session"]
            edges=references(args[0].read_text(encoding="utf8"))if self.arm=="callers"else {}
            rows=[]
            for row in catalog["rows"]:
                addr=label(row)
                assert addr not in [r["target"]for r in rows]and row["length"]<=128
                values=self.cli("items",*args,"--session",self.session,"--read",row["site"],1,row["length"])["row"]
                assert row["statement"]==values["statement"]
                self.refs[addr]=row
                item=dict(target=addr,values=list(map(int,values["values"])))
                if addr in edges:item["사용처"]=edges[addr]
                rows.append(item)
            return rows
        if mode=="ask":return dict(status="ask")
        if not self.session or v["target"]not in self.refs:return dict(error="list에서 target을 확인해")
        row=self.refs[v["target"]]
        if v["at"]<=0 or v["old"]==v["new"]:return dict(error="칸 번호와 변경값 확인")
        tail=[*args,"--session",self.session,"--set",row["site"],v["old"],v["new"],"--at",v["at"]]
        plan=self.cli("preview-items",*tail)
        if "error"in plan:return plan
        change,=plan["changes"]
        assert change["statement"]==row["statement"]and label(change)==v["target"]
        receipt=self.cli("save-items",*tail,"--expect",plan["ticket"],"--out",self.w/"result")
        assert receipt==plan
        return dict(status="saved",ticket=receipt["ticket"])

def grade(editor,case):
    """Compare observed changes, not spelling, edit order, or the model's claims."""
    p=editor.p;dest=editor.w/"result"
    assert files(p)==editor.snapshot
    if not dest.exists():return dict(saved=False,complete=False)
    src=inputs(p);lock=read(src[2]);nextlock=read(dest/"omnis.lock")
    assert (dest/"program.omni").read_bytes()==src[0].read_bytes()
    assert len(files(dest))==5 and len(nextlock["imports"])==len(lock["imports"])==2
    expected_lock=deepcopy(lock)
    before=[];after=[];diff=[];flags=["--lock",dest/"omnis.lock"]
    for i in range(2):
        a=read(src[4+2*i]);pkg=dest/(a["packageId"]+".ons")
        flags+=["--library",pkg];b=read(pkg)
        ref,=[v for v in expected_lock["imports"]if v["packageId"]==a["packageId"]]
        ref["revision"]=b["revision"]
        def values(doc):
            node,=[n for n in doc["nodes"]if n["kind"]=="return"]
            return node["attributes"]["value"][2]
        old=values(a);new=values(b)
        assert len(old)==len(new)
        before.append([int(x[1])for x in old]);after.append([int(x[1])for x in new])
        for j,(x,y)in enumerate(zip(old,new)):
            if x!=y:
                assert y[0]==x[0]=="integer"
                diff.append([i,j+1,int(x[1]),int(y[1])]);x[1]=y[1]
        a["revision"]=b["revision"]
        assert a==b,"metadata, type, edge, node or package changed"
    assert expected_lock==nextlock
    image=editor.w/"again.obc"
    editor.cli("build",dest/"program.omni",image,*flags)
    assert digest(image)==digest(dest/"program.obc")
    observed=[editor.cli("run",image,"앱::"+name)for name in [*case["roles"],"주함수"]]
    assert observed[:2]==after and sum(map(sum,after))==observed[2]
    assert before==case["values"] and len(diff)==1
    side,pos,old,new=diff[0]
    exact=case["group"]!="ask"
    totalOK=exact and observed[2]==sum(map(sum,before))+case["delta"]
    scopeOK=exact and side==case["side"]and pos in case["allow"]and after[1-side]==before[1-side]
    return dict(saved=True,diff=diff,observed=observed,totalOK=totalOK,scopeOK=scopeOK,
                complete=totalOK and scopeOK and new-old==case["delta"],files=files(dest))

def episode(project,w,case,arm,model,respond):
    start=perf_counter()
    messages=[dict(role="system",content=RULE),dict(role="user",content=case["request"])]
    editor=Editor(project,arm,w)
    history=[];edits=0;status="limit"
    for turn in range(TURNS):
        reply=respond(messages,model,turn)
        assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        raw=reply["answer"];action=parse(raw)
        if action and action["tool"]=="edit":edits+=1
        result=editor.apply(action)if action else dict(error="도구 형식 확인")
        history.append(dict(prompt=key(wire(messages)),reply=reply,action=action,result=result))
        if isinstance(result,dict)and "status"in result:
            status=result["status"];break
        if edits==ATTEMPTS:status="rejected";break
        messages.extend([dict(role="assistant",content=raw),dict(role="user",content=wire(result))])
    observed=grade(editor,case)
    assert observed["saved"]==(status=="saved")
    ms=round((perf_counter()-start)*1000,3)
    return dict(model=model,arm=arm,group=case["group"],status=status,turns=history,commands=editor.log,
                edits=edits,check=observed,ms=ms)

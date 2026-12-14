"""Inspect linked integer expressions, prepare a checked proposal, never save it."""
import argparse
import json
import re
import subprocess
import sys
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
from hashlib import sha256
from time import perf_counter

HERE=Path(__file__).resolve().parent
if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_literal_base",HERE/"omnis_review.py")
base=module_from_spec(spec)
spec.loader.exec_module(base)
wire=base.wire
RULE="""옴니스 편집기로 요청에 해당하는 식의 정수 한 곳을 바꿔. 응답마다 JSON으로 도구 하나를 호출해. 최대 4회, 그중 edit 최대 2회.
먼저 list로 대상과 현재 정수들을 확인해. 더 필요하면 source로 앱 원문과 조회한 식을 읽어. 사용처와 조건을 확인해. then은 조건이 맞을 때, else는 그 밖의 경우야.
edit는 조회한 target(문장 표지), old(현재 정수), new(새 정수), at(그 문장의 values 안에서 왼쪽부터 1로 세는 정수 순번)을 써. 첫 제안이 최종이야. 모호하면 ask로 보류해.
list, source, ask는 tool만 써."""
def load(p,h):
    data=p.read_bytes()
    if sha256(data).hexdigest()!=h:raise ValueError("E_SNAPSHOT")
    return json.loads(data,object_pairs_hook=base.distinct)
def formula(expr,names):
    """Display only. No execution or reconstruction of editable nodes from text."""
    def show(x):
        tag=x[0]
        if tag=="integer":return x[1]
        if tag=="ref":return names[x[1]]
        if tag=="binary":return "("+show(x[2])+" "+x[1]+" "+show(x[3])+")"
        if tag=="unary":return "("+x[1]+show(x[2])+")"
        if tag=="call":return names[x[1]]+"("+", ".join(names[k]+"="+show(v)for k,v in x[2])+")"
        if tag=="list":return "["+", ".join(show(v)for v in x[2])+"]"
        if tag=="variant"and len(x)==4:return x[2]+"("+show(x[3])+")"
        raise ValueError("E_FORM")
    try:return show(expr)
    except (ValueError,KeyError,IndexError,TypeError):return expr

class Review(base.Review):
    inline=False
    def tools(self):
        return []if self.closed else list(base.MENU)
    def native(self,*args):
        start=perf_counter()
        proc=subprocess.run([HERE/"omnis.exe",*map(str,args)],capture_output=True,timeout=30)
        self.log.append(dict(command=args[0],rc=proc.returncode,ms=round((perf_counter()-start)*1000,3)))
        if proc.returncode:
            error=re.search(rb"\] (E_[A-Z_]+):",proc.stderr)
            if error and proc.returncode==2 and args[0]in ("literals","preview-literals"):
                return dict(error=error[1].decode("ascii"))
            raise ValueError("E_ENGINE")
        return json.loads(proc.stdout,object_pairs_hook=base.distinct)
    def expressions(self):
        # Only look up original, checked, hash-bound packages. Temporary site
        # numbers never select nodes in a different revision or package.
        lock=load(self.inputs[1],self.initial[1])
        imported={x["alias"]:x for x in lock["imports"]}
        by_id={}
        for p,h in zip(self.inputs[2:],self.initial[2:]):
            package=load(p,h)
            nodes={n["id"]:n for n in package["nodes"]}
            names={k:n["attributes"]["name"]for k,n in nodes.items()if "name"in n["attributes"]}
            by_id[package["packageId"]]=package["revision"],nodes,names
        result={}
        for target,r in self.refs.items():
            link=imported[r["alias"]]
            revision,nodes,names=by_id[link["packageId"]]
            if link["revision"]!=revision or link["module"]!=r["module"]or names[r["functionId"]]!=r["function"]:
                raise ValueError("E_SNAPSHOT")
            node=nodes[r["statement"]["id"]]
            if node["kind"]!=r["statement"]["kind"]:raise ValueError("E_SNAPSHOT")
            fields=node["attributes"]
            expr,=[fields[k]for k in ("value","count","items","test")if k in fields]
            result[target]=formula(expr,names)
        return result
    def list_rows(self):
        self.refs={}
        args=self.args+(["--session",self.session]if self.session else [])
        doc=self.native("literals",*args,"--context",1,128)
        if "error"in doc:return doc
        if doc["format"]!="omnis-literal-context/1"or self.session and doc["session"]!=self.session:
            return dict(error="E_SNAPSHOT")
        if not doc["total"]:return dict(error="E_EMPTY")
        if doc["moreSites"]or len(doc["rows"])!=doc["total"]or any(r["moreValues"]for r in doc["rows"]):
            return dict(error="E_PAGE")
        self.refs={"s"+str(r["site"]):r for r in doc["rows"]}
        if len(self.refs)!=doc["total"]:raise ValueError("E_SITE")
        self.session=doc["session"]
        details=self.expressions()if self.inline else {}
        rows=[]
        for k,r in self.refs.items():
            if not len(r["values"])==len(r["paths"])==r["length"]:raise ValueError("E_SITE")
            role=[a["kind"]for a in reversed(r["ancestors"])]+[r["statement"]["kind"]]
            field=r["statement"].get("name")
            if field:role.append(field)
            row=dict(target=k,함수=r["alias"]+"::"+r["function"],위치="/".join(role),
                     values=list(map(int,r["values"])),사용처=[v["name"]for v in r["consumers"]])
            if self.inline:row["식"]=details[k]
            rows.append(row)
        return rows
    def accept(self,a,offered):
        r=super().accept(a,offered)
        if isinstance(r,dict)and "program"in r and self.refs:
            r["식"]=self.expressions()
            if self.hashes()!=self.initial:
                self.refs={};self.session=None;self.closed=True
                return dict(error="E_SNAPSHOT",status="stale")
        return r
    def review(self,a):
        if not self.session or a["target"]not in self.refs:return {"error":"list에서 target을 확인해"}
        r=self.refs[a["target"]];at=a["at"]
        if not 1<=at<=r["length"]or a["old"]==a["new"]:return {"error":"순번과 변경값 확인"}
        if r["values"][at-1]!=str(a["old"]):return {"error":"그 순번의 기존 정수를 확인해"}
        tail=[*self.args,"--session",self.session,"--set",r["site"],a["old"],a["new"],"--at",at]
        plan=self.native("preview-literals",*tail)
        if "error"in plan:return plan
        x,=plan["changes"]
        if (plan["format"]!="omnis-literal-plan/1"or plan["session"]!=self.session
            or any(x[k]!=r[k]for k in ("site","statement","ancestors","alias","module","function","functionId","length"))
            or x["literalPath"]!=r["paths"][at-1]or x["position"]!=at or x["old"]!=str(a["old"])or x["new"]!=str(a["new"])
            or [v for v in plan["affectedRoots"]if v["unit"]==0]!=r["consumers"]):
            raise ValueError("E_PLAN")
        if self.hashes()!=self.initial:return {"error":"E_SNAPSHOT"}
        return self.finish(plan,tail)
    def run(self,request,respond,rule=RULE):
        return super().run(request,respond,rule)

def main():
    p=argparse.ArgumentParser(description="옴니스 식의 정수 한 곳 변경 미리보기")
    p.add_argument("--source",required=True);p.add_argument("--lock",required=True)
    p.add_argument("--library",action="append",required=True)
    p.add_argument("--request",required=True);p.add_argument("--inline",action="store_true")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stdio",action="store_true")
    mode.add_argument("--local-model",choices=["qwen2.5-coder:7b","llama3.1:8b"])
    opt=p.parse_args()
    app=Review(opt.source,opt.lock,opt.library);app.inline=opt.inline
    def respond(messages,schema,i):
        if opt.local_model:return base.local(opt.local_model,messages,schema)
        print(wire(dict(messages=messages,format=schema)),flush=True)
        line=sys.stdin.readline(8194)
        if not line or len(line)>8193:raise ValueError("E_INPUT")
        return dict(answer=line.strip())
    run=app.run(opt.request,respond)
    print(wire(dict(status=run["status"],saved=False,proposal=run["turns"][-1]["result"]if run["status"]=="review"else None)))
if __name__=="__main__":
    try:main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,subprocess.SubprocessError,base.http.client.HTTPException)as e:
        print(wire(dict(status="error",saved=False,reason=str(e)if re.fullmatch("E_[A-Z_]+",str(e))else"E_REVIEW")))
        raise SystemExit(2)

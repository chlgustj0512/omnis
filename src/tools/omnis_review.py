"""Optional local adapter for Omnis edit proposals. Never saves or runs a user's program."""
from pathlib import Path
from time import perf_counter
from hashlib import sha256
from copy import deepcopy
import argparse
import http.client
import json
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent
RULE="""옴니스 편집기에서 요청대로 정수 목록의 한 칸을 고쳐. 응답마다 도구 하나를 JSON으로 호출해. 총 4회, 그중 edit 최대 2회.
list는 편집 가능한 대상과 현재 목록을 조회해. source는 사용처가 적힌 프로그램을 읽어. 먼저 list로 대상을 확인하고 사용처 정보가 더 필요하면 source로 찾아.
edit는 조회한 target(별명::함수명), old(현재 정수), new(새 정수), at(1부터 세는 칸 번호)을 써. 첫 제안이 최종이야. 요청이 모호하면 ask로 보류해.
list, source, ask는 tool만 써."""
SCHEMA={"type":"object","properties":{"tool":{"type":"string","enum":["list","source","edit","ask"]},
        "target":{"type":"string"},"old":{"type":"integer"},"new":{"type":"integer"},"at":{"type":"integer"}},
        "required":["tool"],"additionalProperties":False}
MENU=SCHEMA["properties"]["tool"]["enum"]
ENTRY="편집순서::다음도구"
TURNS=4
ATTEMPTS=2
def wire(v):
    return json.dumps(v,ensure_ascii=False,separators=(",",":"))
def key(text):
    return sha256(text.encode("utf8")).hexdigest()
def distinct(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError("E_DUPLICATE")
        d[k]=v
    return d
def action(raw):
    try:
        if type(raw)!=str or len(raw.encode("utf8"))>8192:return
        data=json.loads(raw,object_pairs_hook=distinct)
        if type(data)!=dict or type(data.get("tool"))!=str:return
        if data["tool"]in ("list","source","ask"):return dict(tool=data["tool"])
        if data["tool"]!="edit" or set(data)!={"tool","at","target","old","new"}:return
        if type(data["target"])!=str or any(type(data[k])!=int or data[k].bit_length()>4096 for k in ("old","new","at")):return
        data["target"].encode("utf8")
        return data
    except (ValueError,RecursionError,TypeError,UnicodeError):return

class Review:
    def __init__(self,source,lock,libraries):
        self.inputs=[Path(p).resolve(strict=True) for p in (source,lock,*libraries)]
        self.args=[self.inputs[0],"--lock",self.inputs[1]]
        for lib in self.inputs[2:]:self.args+=["--library",lib]
        self.log=[];self.events=[];self.refs={};self.session=None;self.closed=False
        self.initial=self.hashes()
    def hashes(self):
        return [sha256(p.read_bytes()).hexdigest()for p in self.inputs]
    def native(self,*args):
        start=perf_counter()
        proc=subprocess.run([HERE/"omnis.exe",*map(str,args)],capture_output=True,timeout=30)
        self.log.append(dict(command=args[0] if args[0]!="run"else "menu",rc=proc.returncode,ms=round((perf_counter()-start)*1000,3)))
        if proc.returncode:
            code=re.search(rb"\] (E_[A-Z_]+):",proc.stderr)
            if code and proc.returncode==2 and args[0]in ("items","preview-items"):
                return {"error":code[1].decode("ascii")}
            raise ValueError("E_ENGINE")
        return json.loads(proc.stdout,object_pairs_hook=distinct)
    def tools(self):
        if self.closed:return []
        result=self.native("run",HERE/"menu.obc",ENTRY,"--arg",wire(self.events))
        if result not in ([],MENU,["list","source","ask"]):raise ValueError("E_POLICY")
        if "edit"in result and not (self.session and self.refs):raise ValueError("E_LOOKUP")
        return result
    def list_rows(self):
        self.refs={}
        args=self.args+(["--session",self.session]if self.session else [])
        doc=self.native("items",*args,"--context","1","128")
        if "error"in doc:return doc
        if doc["format"]!="omnis-item-context/1"or (self.session and self.session!=doc["session"]):return {"error":"E_SNAPSHOT"}
        rows=doc["rows"]
        if not rows:return {"error":"E_EMPTY"}
        if doc["moreSites"]or doc["total"]!=len(rows)or any(r["moreValues"]for r in rows):return {"error":"E_PAGE"}
        refs={r["alias"]+"::"+r["function"]:r for r in rows}
        if len(refs)!=len(rows):return {"error":"E_AMBIGUOUS"}
        self.refs=refs
        self.session=doc["session"]
        return [dict(target=k,values=[int(v)for v in row["values"]],사용처=[r["name"]for r in row["consumers"]])for k,row in refs.items()]
    def review(self,a):
        if not self.session or a["target"]not in self.refs:return {"error":"list에서 target을 확인해"}
        if a["at"]<=0 or a["old"]==a["new"]:return {"error":"칸 번호와 변경값 확인"}
        row=self.refs[a["target"]]
        tail=[*self.args,"--session",self.session,"--set",row["site"],a["old"],a["new"],"--at",a["at"]]
        plan=self.native("preview-items",*tail)
        if "error"in plan:return plan
        item,=plan["changes"]
        if (plan["format"]!="omnis-item-plan/1"or plan["session"]!=self.session or
            item["statement"]!=row["statement"]or item["site"]!=row["site"]or
            item["alias"]+"::"+item["function"]!=a["target"]or item["position"]!=a["at"]or
            item["old"]!=str(a["old"])or item["new"]!=str(a["new"])or
            [v for v in plan["affectedRoots"]if v["unit"]==0]!=row["consumers"]):
            raise ValueError("E_PLAN")
        if self.hashes()!=self.initial:return {"error":"E_SNAPSHOT"}
        return self.finish(plan,tail)
    def finish(self,plan,tail):
        return dict(status="review",change=plan["changes"][0],affected=plan["affectedRoots"],ticket=plan["ticket"])
    def accept(self,a,offered):
        if self.closed or len(self.events)>=TURNS or self.events.count("편집거절")>=ATTEMPTS:
            raise ValueError("E_CLOSED")
        tool=a["tool"]if a else ""
        if self.hashes()!=self.initial:result=dict(error="E_SNAPSHOT")
        elif not a:result=dict(error="도구 형식 확인")
        elif tool not in offered:result=dict(error="E_ORDER")
        elif tool=="list":result=self.list_rows()
        elif tool=="source":
            raw=self.inputs[0].read_bytes()
            if len(raw)>1048576 or sha256(raw).hexdigest()!=self.initial[0]:result=dict(error="E_SOURCE")
            else:result=dict(program=raw.decode("utf-8-sig"))
        elif tool=="ask":result=dict(status="ask")
        else:result=self.review(a)
        if self.hashes()!=self.initial:result=dict(error="E_SNAPSHOT")
        if isinstance(result,dict)and result.get("error")=="E_SNAPSHOT":
            self.refs={};self.session=None;result["status"]="stale"
        if isinstance(result,dict)and "status"in result:
            self.closed=True
            event="종료"
        elif tool=="list":event="목록확인"if type(result)==list and result else "목록미확인"
        elif tool=="edit":event="편집거절"
        elif tool=="source":event="원문조회"
        else:event="형식오류"
        self.events.append(event)
        if len(self.events)>=TURNS or self.events.count("편집거절")>=ATTEMPTS:self.closed=True
        return result
    def run(self,request,respond,rule=RULE):
        if not request.strip():raise ValueError("E_REQUEST")
        messages=[dict(role="system",content=rule),dict(role="user",content=request)]
        history=[];edits=0;status="limit"
        for i in range(TURNS):
            if self.hashes()!=self.initial:status="stale";break
            offered=self.tools()
            if not offered:break
            schema=deepcopy(SCHEMA);schema["properties"]["tool"]["enum"]=offered
            message_hash=key(wire(messages));schema_hash=key(wire(schema))
            reply=respond(messages,schema,i)
            a=action(reply["answer"])
            if a and a["tool"]=="edit":edits+=1
            result=self.accept(a,offered)
            history.append(dict(prompt=message_hash,schema=schema_hash,offered=offered,
                reply=reply,action=a,result=result,event=self.events[-1]))
            if type(result)==dict and "status"in result:status=result["status"];break
            if edits>=ATTEMPTS:status="rejected";break
            messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(result))])
        self.closed=True
        return dict(status=status,edits=edits,turns=history,commands=self.log)

def local(model,messages,schema):
    # No automatic pulls, URL arguments, proxy resolution, or redirects.
    payload=dict(model=model,messages=messages,format=schema,options=dict(seed=17,temperature=.2,num_ctx=8192,num_predict=180),stream=False)
    c=http.client.HTTPConnection("127.0.0.1",11434,timeout=240)
    try:
        c.request("POST","/api/chat",wire(payload).encode("utf8"),{"Content-Type":"application/json"})
        response=c.getresponse()
        if response.status!=200:raise ValueError("E_LOCAL_MODEL")
        raw=json.loads(response.read(65536))
        return dict(answer=raw["message"]["content"],input=raw["prompt_eval_count"],output=raw["eval_count"])
    finally:c.close()

def main():
    p=argparse.ArgumentParser(description="옴니스 변경 미리보기 전용. 프로그램과 모델 답변을 저장하지 않습니다.")
    p.add_argument("--source",type=Path);p.add_argument("--lock",type=Path)
    p.add_argument("--library",type=Path,action="append")
    p.add_argument("--request")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo",action="store_true",help="내장된 장터 예제와 두 고정 명령으로 실행")
    mode.add_argument("--stdio",action="store_true",help="표준 입출력으로 명령 하나씩 연결")
    mode.add_argument("--local-model",choices=("qwen2.5-coder:7b","llama3.1:8b"),
                      help="명시적으로 선택한 로컬 서비스에 요청 및 조회 결과 전달")
    opt=p.parse_args()
    if opt.demo:
        if opt.request or opt.source or opt.lock or opt.library:p.error("예제는 별도 인자를 받지 않습니다.")
        path=HERE/"장터"
        session=Review(path/"주문.omni",path/"omnis.lock",[path/"창고.ons",path/"연습.ons"])
        request="판매 수량 마지막 13만 17로 고쳐 줘."
    else:
        if not all([opt.source,opt.lock,opt.library,opt.request]):p.error("원문, 연결표, 꾸러미, 요청을 지정하세요.")
        session=Review(opt.source,opt.lock,opt.library);request=opt.request
    def respond(messages,schema,i):
        if opt.demo:
            return dict(answer=wire([dict(tool="list"),dict(tool="edit",target="판매::수량",old=13,new=17,at=3)][i]))
        if opt.stdio:
            print(wire(dict(messages=messages,format=schema)),flush=True)
            line=sys.stdin.readline(8194)
            if not line or len(line)>8193:raise ValueError("E_INPUT")
            return dict(answer=line.strip())
        return local(opt.local_model,messages,schema)
    r=session.run(request,respond)
    last=r["turns"][-1]["result"]if r["turns"]else {}
    print(wire(dict(status=r["status"],saved=False,menus=[t["offered"]for t in r["turns"]],
                    proposal=last if r["status"]=="review"else None)))
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError,OSError,subprocess.SubprocessError,http.client.HTTPException)as error:
        print(wire(dict(status="error",saved=False,reason=str(error)if re.fullmatch("E_[A-Z_]+",str(error))else "E_REVIEW")))
        raise SystemExit(2)

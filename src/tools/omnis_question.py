"""Read-only CLI. Only a separate human input channel can supply clarification answers."""
import argparse
from copy import deepcopy
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
import json
import re
import secrets
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
def sibling(stem):
    spec=spec_from_file_location("_local_"+stem,ROOT/(stem+".py"))
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
if __name__=="__main__":sys.dont_write_bytecode=True
base=sibling("omnis_review")
guard=sibling("omnis_clarify")

class Review(guard.Clarify,base.Review):
    """One prompt, optionally followed by single-use answers in this process."""
    def __init__(self,*args):
        super().__init__(*args)
        self.pending=None
        self.started=False
    def status(self,kind,**fields):
        self.pending=None
        return dict(status=kind,saved=False,**fields)
    def prompt(self,field,proof):
        q=guard.clarification(field,proof,self.refs)
        if field in ("prior","intent"):
            return self.status("ask",origin="omnis",field=field,question=q["question"],restart=True)
        if field=="target":
            q["choices"]=[dict(number=i,**x)for i,x in enumerate(q["choices"],1)]
        else:
            q["target"]=proof[0][0]
            q["current"]=[str(x)for x in proof[1]]
            if field=="value":q["question"]="현재 값과 원하는 최종 값을 정수 두 개로 적어 주세요."
        q.update(saved=False,nonce=secrets.token_hex(16))
        self.pending=(q["nonce"],field,deepcopy(proof),self.session)
        return q
    def begin(self,request,model):
        if self.started:raise ValueError("E_CLOSED")
        self.started=True
        r=self.run(request,model)
        last=r["turns"][-1]["result"]if r["turns"]else {}
        if r["status"]=="ask"and last.get("origin")=="omnis":
            return self.prompt(last["field"],guard.evidence(request,self.refs))
        if r["status"]=="review":return self.status("review",proposal=last,origin="model")
        if r["status"]=="ask":return self.status("ask",origin="model",restart=True,
                question="대상과 바꿀 값을 더 구체적으로 알려 주세요.")
        return self.status(r["status"])
    def respond(self,nonce,line):
        if not self.pending:raise ValueError("E_CLOSED")
        ticket,field,proof,session=self.pending
        if type(nonce)!=str or nonce!=ticket:raise ValueError("E_QUESTION")
        self.pending=None
        if type(line)!=str or len(line)>2100:raise ValueError("E_ANSWER")
        if not line.strip():return self.status("cancelled")
        if session!=self.session or self.hashes()!=self.initial:return self.status("stale")
        tokens=line.split()
        if not all(re.fullmatch(r"-?(?:0|[1-9][0-9]{0,999})",v)and v!="-0"for v in tokens):
            raise ValueError("E_ANSWER")
        values=list(map(int,tokens))
        if field=="target":
            if len(values)!=1 or not 1<=values[0]<=len(self.refs):raise ValueError("E_TARGET")
            label=list(self.refs)[values[0]-1]
            proof[0]=[label];proof[1]=list(map(int,self.refs[label]["values"]))
        elif field=="position":
            eligible=[i for i,v in enumerate(proof[1],1)if v==proof[2][0]]
            if len(values)!=1 or values[0]not in eligible:raise ValueError("E_POSITION")
            proof[4:]=["at",values[0]]
        elif field=="value":
            if len(values)!=2 or values[0]not in proof[1]or values[0]==values[1]:raise ValueError("E_VALUE")
            if proof[2]and values[0]!=proof[2][0]:raise ValueError("E_PRIOR")
            proof[2:4]=[values,"set"]
        else:raise ValueError("E_STATE")
        # Ask again when another item is missing. Never reuse the model's guess as the human's answer.
        probe=dict(target=proof[0][0],old=0,new=0,at=0)
        decision=guard.evaluate(self.native,proof,probe)
        if decision[0]=="ask":return self.prompt(decision[1],proof)
        flags=[part for x in proof for part in ("--arg",base.wire(x))]
        planned=self.native("run",ROOT/"answer.obc","변경확인::답변계획",*flags)
        if (type(planned)!=list or len(planned)!=3 or any(type(v)!=int or v.bit_length()>4096 for v in planned)):
            raise ValueError("E_INCOMPLETE")
        change=dict(target=proof[0][0],old=planned[0],new=planned[1],at=planned[2])
        if guard.evaluate(self.native,proof,change)!=["review"]:raise ValueError("E_CONFLICT")
        plan=base.Review.review(self,change)
        if self.hashes()!=self.initial:return self.status("stale")
        if plan.get("status")!="review":raise ValueError("E_REVIEW")
        return self.status("review",proposal=plan,origin="human")

def demo():
    p=ROOT/"장터"
    return Review(p/"주문.omni",p/"omnis.lock",[p/"창고.ons",p/"연습.ons"])
def scripted(messages,schema,i):
    return dict(answer=base.wire([dict(tool="list"),
        dict(tool="edit",target="판매::수량",old=13,new=17,at=1)][i]))

def main():
    p=argparse.ArgumentParser(description="옴니스 질문과 변경 미리보기. 저장하지 않습니다.")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo",action="store_true",help="장터 예제의 고정 도구 답변 사용")
    mode.add_argument("--stdio",action="store_true",help="모델용 표준 입출력. 사용자 질문이 나오면 종료")
    mode.add_argument("--local-model",choices=["qwen2.5-coder:7b","llama3.1:8b"])
    p.add_argument("--interactive",action="store_true",help="사용자가 직접 정수로 답변, 빈 줄이면 취소")
    p.add_argument("--source",type=Path);p.add_argument("--lock",type=Path)
    p.add_argument("--library",action="append",type=Path);p.add_argument("--request")
    opt=p.parse_args()
    if opt.stdio and opt.interactive:p.error("모델 응답과 사용자의 답변을 같은 경로로 받을 수 없습니다.")
    if opt.demo:
        if opt.source or opt.lock or opt.library or opt.request:p.error("예제는 별도 프로젝트를 받지 않습니다.")
        app=demo();request="판매 수량 13을 17로 바꿔 줘."
    else:
        if not all([opt.source,opt.lock,opt.library,opt.request]):p.error("프로그램, 연결표, 꾸러미와 요청이 필요합니다.")
        app=Review(opt.source,opt.lock,opt.library);request=opt.request
    def model(messages,schema,i):
        if opt.demo:return scripted(messages,schema,i)
        if opt.stdio:
            print(base.wire(dict(messages=messages,format=schema)),flush=True)
            line=sys.stdin.readline(8194)
            if not line or len(line)>8193:raise ValueError("E_INPUT")
            return dict(answer=line.strip())
        return base.local(opt.local_model,messages,schema)
    result=app.begin(request,model)
    while opt.interactive and app.pending:
        print(result["question"],flush=True)
        if "current"in result:print(result["target"]," · ".join(result["current"]))
        for x in result["choices"]:
            if type(x)==dict:print(x["number"],x["target"],", ".join(x["uses"]))
            else:print(x,"번째 칸")
        print("번호 또는 값 입력 (빈 줄은 취소)",flush=True)
        result=app.respond(result["nonce"],sys.stdin.readline(2102))
    result.pop("nonce",None)
    if result["status"]=="ask":result["restart"]=True
    print(base.wire(result))

if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError,OSError,subprocess.SubprocessError,base.http.client.HTTPException)as e:
        print(base.wire(dict(status="error",saved=False,reason=str(e)if re.fullmatch("E_[A-Z_]+",str(e))else"E_REVIEW")))
        raise SystemExit(2)

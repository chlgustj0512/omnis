"""Optional executable review of proposals. Only the test harness can save a copy."""
import argparse
import json
from pathlib import Path
import sys
from importlib.util import spec_from_file_location,module_from_spec

HERE=Path(__file__).resolve().parent
if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_omnis_literal_review",HERE/"omnis_literals.py")
ui=module_from_spec(spec)
spec.loader.exec_module(ui)
base=ui.base
wire=base.wire
RULE="""옴니스 정수 한 곳을 고치는 작업이다. JSON 도구를 한 번에 하나씩 써. 응답은 총 4회, edit는 최대 2회다.
1. list로 번호표를 찾아. 요청에 정보가 빠졌다면 ask로 멈춰. 위치를 묻는 대신 사용처 이름과 조건을 확인해. source는 앱 원문이 더 필요할 때만 써.
2. 식의 [번호]는 바로 뒤 수의 slot이다. edit에 선택한 slot과 새 정수 new를 써. 같은 수가 여럿이면 단가, 기본료, 구간을 구별해.
3. 제안이 요청과 맞으면 confirm으로 확정해. 다르면 edit로 원래 번호표에서 다시 골라. 실행 예가 있으면 다른 용도와 구간을 유지했는지 확인해.
edit 외에는 tool만 출력해."""
def schema(tools,n):
    fields=dict(tool=dict(type="string",enum=tools))
    if "edit" in tools:
        fields.update(slot=dict(type="integer",enum=list(range(1,n+1))),new=dict(type="integer"))
    return dict(type="object",properties=fields,required=["tool"],additionalProperties=False)

def parse(text,tools):
    try:
        if not isinstance(text,str) or len(text.encode())>8192:return
        a=json.loads(text,object_pairs_hook=base.distinct)
        if type(a)!=dict or a.get("tool")not in tools:return
        if a["tool"]=="edit":
            if set(a)!={"tool","slot","new"} or any(type(a[k])!=int or a[k].bit_length()>4096 for k in ("slot","new")):return
        elif set(a)!={"tool"}:return
        return a
    except (ValueError,UnicodeError,TypeError,RecursionError):return

def marked(expr,nums):
    # Never assign indices by a text search. Consume the native paths exactly.
    used=[]
    def visit(e,path):
        if path in nums:
            index,value=nums[path]
            used.append(path)
            return f"[{index}]{value}"
        tag=e[0]
        if tag=="ref":return names[e[1]]
        if tag=="binary":return "("+visit(e[2],path+".L")+" "+e[1]+" "+visit(e[3],path+".R")+")"
        if tag=="unary":return "("+e[1]+visit(e[2],path+".L")+")"
        if tag=="call":return names[e[1]]+"("+", ".join(names[k]+"="+visit(v,path+f".A{i}")for i,(k,v)in enumerate(e[2],1))+")"
        if tag=="list":return "["+", ".join(visit(v,path+f".I{i}")for i,v in enumerate(e[2],1))+"]"
        raise ValueError("E_FORM")
    tree,names=expr
    result=visit(tree,"$")
    if used!=list(nums):raise ValueError("E_FORM")
    return result

class Review(ui.Review):
    samples=False
    def catalog(self):
        rows=self.list_rows()
        if not isinstance(rows,list):return rows
        # Look up each checked statement in its own package, including when
        # the same UUID is used in distinct packages.
        sources={};self.slots={};self.groups={};self.centers=set();out=[]
        for p,h in zip(self.inputs[2:],self.initial[2:]):
            pkg=ui.load(p,h)
            nodes={n["id"]:n for n in pkg["nodes"]}
            names={k:n["attributes"]["name"]for k,n in nodes.items()if "name"in n["attributes"]}
            sources[pkg["packageId"]]=(pkg["revision"],nodes,names)
        refs={r["alias"]:r for r in ui.load(self.inputs[1],self.initial[1])["imports"]}
        conditions={}
        for row in rows:
            target=row["target"];r=self.refs[target]
            link=refs[r["alias"]]
            revision,nodes,names=sources[link["packageId"]]
            if revision!=link["revision"] or link["module"]!=r["module"] or names[r["functionId"]]!=r["function"]:
                raise ValueError("E_SNAPSHOT")
            key=(r["alias"],r["functionId"])
            for u in r["consumers"]:
                if u["visibility"]=="public":
                    label=(u["module"]+"::" if u.get("module")else "")+u["name"]
                    self.groups.setdefault(label,set()).add(key)
            sid=r["statement"]["id"];node=nodes[sid]
            expr,=[node["attributes"][k]for k in ("value","count","items","test")if k in node["attributes"]]
            nums={}
            for i,(path,value)in enumerate(zip(r["paths"],row["values"],strict=True),1):
                idx=len(self.slots)+1
                if idx>128:raise ValueError("E_PAGE")
                self.slots[idx]=dict(target=target,old=value,at=i)
                nums[path]=idx,value
            text=marked((expr,names),nums)
            if node["kind"]=="if":
                conditions[key,sid]=ui.formula(expr,names)
                if (len(nums)==1 and expr[0]=="binary" and expr[1]in (">",">=","<","<=","==","!=")
                        and any(v[0]=="ref"for v in expr[2:4])):
                    self.centers.add(row["values"][0])
            out.append((key,r,row,text))
        self.labels={}
        items=[]
        for key,r,row,text in out:
            trail=[]
            for a in reversed(r["ancestors"]):
                if a["kind"]=="if":trail.append(conditions.get((key,a["id"]),"조건식은 원문 확인"))
                else:trail.append({"then":"참","else":"거짓"}.get(a["kind"],a["kind"]))
            label=dict(함수=row["함수"],사용처=row["사용처"],분기=trail,종류=r["statement"]["kind"],식=text)
            self.labels[row["target"]]=label
            items.append(label)
        return items
    def inputs_for(self,change):
        # Inspect every public consumer belonging to a single function. Do
        # not use the user request, evaluation answers, or validation inputs.
        names=[label for label,owners in self.groups.items()if len(owners)==1]
        centers=set(self.centers)
        if change["statement"]["kind"]=="if":centers.add(int(change["new"]))
        points=sorted({x+j for x in centers for j in (-1,0,1)} or {0,1})
        if not names or len(names)*len(points)>128:raise ValueError("E_PROBES")
        return [(name,x)for name in names for x in points]
    def finish(self,plan,tail):
        change=plan["changes"][0]
        result=dict(제안=self.labels[self.command["target"]],번호=self.slot,기존=self.command["old"],변경=self.command["new"])
        if self.samples:
            pairs=self.inputs_for(change)
            extra=[v for name,x in pairs for v in ("--probe",name,"--arg",x)]
            checked=self.native("preview-literals",*tail,*extra)
            if "error"in checked:return checked
            if (checked["format"]!="omnis-literal-plan/2"or not checked["checksPassed"]or any(
                    plan[k]!=checked[k]for k in plan if k not in ("format","ticket"))):raise ValueError("E_PLAN")
            values=[]
            for (name,x),r in zip(pairs,checked["probes"],strict=True):
                if (r["entry"]!=name or r["args"]!=[str(x)]or r["rule"]!="observe"or not r["pass"]):raise ValueError("E_PLAN")
                values.append([name,x,r["before"],r["after"]])
            result["실행 예 (함수, 입력, 변경 전, 변경 후)"]=values
            plan=checked;tail=[*tail,*extra]
        if self.hashes()!=self.initial:return dict(error="E_SNAPSHOT")
        self.pending=plan,tail,self.command
        return result
    def confirm(self,plan,tail,command):
        return dict(status="review",change=plan["changes"][0],ticket=plan["ticket"],probes=plan.get("probes",[]))
    def run(self,request,respond,rule=RULE):
        if self.closed or not request.strip():raise ValueError("E_REQUEST")
        self.slots={};self.pending=None
        history=[];edits=0;status="limit";read=False
        messages=[dict(role="system",content=rule),dict(role="user",content=request)]
        for i in range(base.TURNS):
            if self.hashes()!=self.initial:status="stale";break
            tools=["ask"]
            if not self.slots:tools.insert(0,"list")
            else:
                if not read and not self.pending:tools.insert(0,"source")
                if edits<base.ATTEMPTS:tools.insert(0,"edit")
                if self.pending:tools.insert(0,"confirm")
            spec=schema(tools,len(self.slots))
            reply=respond(messages,spec,i)
            a=parse(reply["answer"],tools)
            tool=a["tool"]if a else ""
            result={"error":"도구 형식 확인"}
            if self.hashes()!=self.initial:result=dict(status="stale")
            elif tool=="list":result=self.catalog()
            elif tool=="source":
                read=True
                result=dict(program=self.inputs[0].read_bytes().decode("utf-8-sig"))
            elif tool=="ask":result=dict(status="ask")
            elif tool=="edit":
                self.pending=None
                edits+=1;self.slot=a["slot"]
                if self.slot not in self.slots:result=dict(error="E_SITE")
                else:
                    self.command=dict(tool="edit",**self.slots[self.slot],new=a["new"])
                    result=self.review(self.command)
            elif tool=="confirm":result=self.confirm(*self.pending)
            if self.hashes()!=self.initial or (type(result)==dict and result.get("error")=="E_SNAPSHOT"):
                result=dict(status="stale")
            history.append(dict(prompt=base.key(wire(messages)),schema=spec,reply=reply,action=a,result=result))
            if isinstance(result,dict)and "status"in result:
                status=result["status"];break
            if edits==base.ATTEMPTS and not self.pending:status="rejected";break
            messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(result))])
        self.closed=True;self.refs={};self.pending=None;self.slots={}
        return dict(status=status,edits=edits,turns=history,commands=self.log)

def main():
    p=argparse.ArgumentParser(description="선택한 정수의 변경을 검토합니다. 새 프로젝트를 저장하지 않습니다.")
    p.add_argument("--source",required=True);p.add_argument("--lock",required=True)
    p.add_argument("--library",action="append",required=True)
    p.add_argument("--request",required=True)
    p.add_argument("--run-examples",action="store_true",help="파일·작업·통신 효과 없는 사용처를 실행합니다.")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stdio",action="store_true");mode.add_argument("--local-model",choices=["qwen2.5-coder:7b","llama3.1:8b"])
    opt=p.parse_args()
    app=Review(opt.source,opt.lock,opt.library);app.samples=opt.run_examples
    def respond(messages,schema,i):
        if opt.local_model:return base.local(opt.local_model,messages,schema)
        print(wire(dict(messages=messages,format=schema)),flush=True)
        return dict(answer=sys.stdin.readline(8194).strip())
    result=app.run(opt.request,respond)
    print(wire(dict(saved=False,status=result["status"],proposal=result["turns"][-1]["result"]if result["status"]=="review"else None)))
if __name__=="__main__":
    try:main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,base.subprocess.SubprocessError,base.http.client.HTTPException)as e:
        print(wire(dict(status="error",saved=False,reason=str(e)if base.re.fullmatch("E_[A-Z_]+",str(e))else "E_REVIEW")))
        raise SystemExit(2)

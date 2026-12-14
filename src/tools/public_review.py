"""Model-facing review of public, pinned input examples. Only the host supplies paths and policy."""
import json,subprocess
from pathlib import Path
from hashlib import sha256
from omnis_values import Session,Reject,form

TURNS,EDITS,WIDTH=5,2,8
PROMPT="""옴니스 프로젝트를 사용자 요청대로 고쳐. 총 5회, 한 번에 JSON 명령 하나, edit는 최대 두 번이야.
먼저 list로 값과 사용처 및 입력 예시를 확인해. source로 원문도 볼 수 있어. 실제 선택이 필요하면 ask의 question으로 사용자가 아는 기능 중 하나를 골라 달라고 물어봐.
edit의 changes 배열에 바꿀 값들을 한 번에 넣어. 항목은 목록 번호 site와 문자열 old, new야. 정수는 십진수, 글자는 내용 그대로, 판정은 true 또는 false. 예시는 모든 기능에 대한 자료이고 정답이 아니야.
미리보기에서 어느 기능이 어떻게 바뀌었는지 확인해. 틀리면 원본 기준으로 전체 변경안을 다시 edit 해. 요청과 일치할 때만 apply로 확정해야 끝나. list, source, apply는 tool만 써."""

def menu(count,edits,pending):
    forms=[form(["list","source"]+(["apply"] if pending else [])),form(["ask"],question="string")]
    if count and edits<EDITS:
        props=dict(site=dict(type="integer",minimum=1,maximum=count),old=dict(type="string"),new=dict(type="string"))
        item=dict(type="object",properties=props,required=list(props),additionalProperties=False)
        edit=form(["edit"],changes="array")
        edit["properties"]["changes"].update(items=item,minItems=1,maxItems=min(WIDTH,count))
        forms.insert(1,edit)
    return {"oneOf":forms}

def parse(text,schema):
    def unique(pairs):
        result=dict(pairs)
        if len(result)!=len(pairs):raise ValueError()
        return result
    def matches(obj,rule):
        typ=rule["type"]
        if typ=="object":
            fields=rule["properties"]
            return type(obj)==dict and obj.keys()==fields.keys() and all(matches(obj[k],f) for k,f in fields.items())
        if typ=="array":
            return type(obj)==list and rule["minItems"]<=len(obj)<=rule["maxItems"] and all(matches(x,rule["items"]) for x in obj)
        if typ=="integer":return type(obj)==int and rule["minimum"]<=obj<=rule["maximum"]
        if typ=="string":return type(obj)==str and ("enum" not in rule or obj in rule["enum"])
        return False
    try:
        data=json.loads(text,object_pairs_hook=unique)
        return data if any(matches(data,r) for r in schema["oneOf"]) else {}
    except (TypeError,ValueError,RecursionError):return {}

def fingerprint(file):
    return sha256(file.read_bytes()).hexdigest()

class PinnedSession(Session):
    def __init__(self,exe,package,revision,examples,sha):
        super().__init__(exe,package)
        if self.revision!=revision:raise Reject("E_REVISION")
        self.examples=Path(examples).resolve(strict=True)
        self.sha=sha
        self.current()
        self.spec=json.loads(self.examples.read_bytes())
        if self.spec["packageId"]!=self.package:raise Reject("E_IDENTITY")
        self.first=None

    def current(self):
        super().current()
        if not self.examples.is_file() or fingerprint(self.examples)!=self.sha:raise Reject("E_EXAMPLES")

    def observe_inputs(self,dest=None,rev=None,required=None):
        self.current()
        if dest is None and self.first is not None:return self.first
        cmd=["run-examples" if dest is None else "compare-examples",self.path,self.revision]
        if dest is not None:cmd.extend([dest,rev])
        cmd.extend([self.examples,self.sha])
        if required is not None:cmd.extend(["--changed-entries",str(required)])
        self.calls.append(cmd[0])
        result=subprocess.run([self.exe,*cmd],capture_output=True,timeout=30)
        self.current()
        if result.returncode not in (0,3) or result.stderr:
            raise Reject("E_OBSERVE")
        doc=json.loads(result.stdout)
        if (doc.get("format")!="omnis-example-results/1" or doc["examplesSha256"]!=self.sha
            or doc["revision"]!=self.revision or doc["packageId"]!=self.package
            or doc.get("afterRevision")!=rev
            or [{k:r[k] for k in ("entry","id","args")} for r in doc["results"]]!=self.spec["cases"]):
            raise Reject("E_EXAMPLES")
        if dest is None:
            if result.returncode or doc["action"]!="run":raise Reject("E_EXAMPLES")
            self.first=doc
        else:
            if doc["action"]!="compared" or not self.first or doc["imageSha256"]!=self.first["imageSha256"]:
                raise Reject("E_COMPARISON")
            changed=set()
            for a,b in zip(doc["results"],self.first["results"],strict=True):
                if any(a[k]!=b[k] for k in b):raise Reject("E_COMPARISON")
                if a["changed"]:changed.add(a["id"])
            if doc["changedEntries"]!=len(changed):raise Reject("E_COMPARISON")
            passed=required is None or len(changed)==required
            if (doc.get("expectedEntries")!=required or doc.get("scopePassed",True)!=passed
                or result.returncode!=(0 if passed else 3)):raise Reject("E_COMPARISON")
        return doc

    def plan_many(self,changes):
        self.current()
        args=[]
        for edit in changes:
            item=self.known[edit["site"]-1]
            for value in (edit["old"],edit["new"]):
                if "\0" in value or len(value)>2048:raise Reject("E_VALUE")
                try:value.encode("utf8")
                except UnicodeError:raise Reject("E_VALUE") from None
            args.extend([item["statement"]["id"],item["at"],item["kind"],edit["old"],edit["new"]])
        if len(subprocess.list2cmdline(list(map(str,args))).encode("utf-16-le"))>50000:raise Reject("E_VALUE")
        receipt=json.loads(self.run("plan-value",self.path,self.revision,*args))
        self.current()
        return receipt,args

    def materialize(self,dest,receipt,args):
        self.current()
        if self.saved or dest.exists():raise Reject("E_CONFLICT")
        params=[self.path,self.revision,dest,receipt["ticket"],*args]
        new=self.run("edit-value",*params)
        checked=json.loads(self.run("verify-value",*params))
        if checked!=dict(count=len(args)//5,verified=True,revision=new):raise Reject("E_EDIT_MISMATCH")
        self.current()
        return new

class PublicReview:
    """One private review directory. The manifest is generated by pin-examples outside this interface."""
    def __init__(self,exe,package,revision,examples,sha,work,*,required=None,enforce=True):
        if required is not None and (type(required)!=int or not 0<=required<=128):raise Reject("E_COUNT")
        if type(enforce)!=bool:raise Reject("E_RULE")
        self.engine=PinnedSession(exe,package,revision,examples,sha)
        self.work=Path(work).resolve(strict=True)
        self.required=required
        self.enforce=enforce
        self.edits=0
        self.pending=None
        self.closed=False

    def schema(self):
        if self.closed:raise Reject("E_CLOSED")
        return menu(len(self.engine.known),self.edits,self.pending is not None)

    def act(self,action):
        schema=self.schema()
        if not action or parse(json.dumps(action),schema)!=action:
            self.pending=None
            raise Reject("E_TOOL")
        s=self.engine
        s.current()
        op=action["tool"]
        if op=="ask":
            if not action["question"].strip():raise Reject("E_QUESTION")
            self.pending=None
            self.closed=True
            return {"question":action["question"]}
        if op=="source":return s.source()
        if op=="list":
            current=s.observe_inputs()
            if self.required is not None and self.required>current["entries"]:raise Reject("E_COUNT")
            data=s.list(True)
            data["입력예시"]=[[r["entry"],r["args"],r["before"]] for r in current["results"]]
            if self.required is not None:data["요청한기능수"]=self.required
            return data
        if op=="edit":
            self.pending=None
            self.edits+=1
            receipt,args=s.plan_many(action["changes"])
            candidate=self.work/f"proposal-{self.edits}.ons"
            new=s.materialize(candidate,receipt,args)
            proof=fingerprint(candidate)
            report=s.observe_inputs(candidate,new,self.required)
            if proof!=fingerprint(candidate):raise Reject("E_EDIT_MISMATCH")
            allowed=report.get("scopePassed",True) or not self.enforce
            if allowed:self.pending=(candidate,new,proof,receipt,args)
            view={"바뀐기능수":report["changedEntries"],"바뀐예시수":report["changedCases"],
                  "바뀜":[[r["entry"],r["args"],r["before"],r["after"]] for r in report["results"] if r["changed"]],
                  "유지":[[r["entry"],r["args"]] for r in report["results"] if not r["changed"]],
                  "확정가능":allowed}
            if self.required is not None:
                view.update(요청한기능수=self.required,개수일치=report["scopePassed"])
            return view
        if op!="apply" or self.pending is None:raise Reject("E_TOOL")
        candidate,new,proof,receipt,args=self.pending
        if not candidate.is_file() or fingerprint(candidate)!=proof:raise Reject("E_EDIT_MISMATCH")
        dest=self.work/"reviewed.ons"
        if s.materialize(dest,receipt,args)!=new or fingerprint(dest)!=proof:raise Reject("E_EDIT_MISMATCH")
        self.closed=s.saved=True
        return dict(ticket=receipt,revision=new)

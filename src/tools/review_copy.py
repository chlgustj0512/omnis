"""Review copies with a pinned comparison scope. Never hand the model a path, key or receipt."""
import json
from hashlib import sha256
from pathlib import Path
from omnis_values import Session,Reject,form

PROMPT="""사용자의 부탁대로 옴니스 값 한 곳만 바꾸고 다른 기능은 유지해. 매번 JSON 도구 하나, 총 5회 이내, edit는 최대 2회야.
먼저 list로 값 번호와 사용처를 찾아. source는 원문을 보여 줘. 사용자가 대상을 고르지 않아 선택이 필요하면 ask의 question에 구체적인 선택지를 물어봐.
edit에 번호 site와 문자열 old, new를 써. 글자는 내용 그대로, 판정은 true 또는 false야. edit는 미리보기야. inspect는 현재 미리보기에서 실제로 바뀐 기능과 그대로인 기능을 보여 줘.
결과가 요청과 다르면 edit로 다시 고쳐. 요청한 기능만 바뀌면 apply로 마지막 미리보기를 확정해야 끝나. list, source, inspect, apply에는 tool만 써."""
TURNS=5
EDITS=2

def public_calls(doc):
    """The host discovers zero-input observers from call sites in the project's main result.
    This is an explicit entry convention for the adapter, not a dynamic call-graph guess."""
    nodes={n["id"]:n for n in doc["nodes"]}
    main=[f for f in nodes.values() if f["kind"]=="function" and not f["attributes"].get("module")
          and f["attributes"]["name"] in ("main","주함수")]
    if len(main)!=1:raise Reject("E_OBSERVERS")
    returns=[nodes[c["id"]] for c in main[0]["children"] if nodes[c["id"]]["kind"]=="return"]
    if len(returns)!=1:raise Reject("E_OBSERVERS")
    value=returns[0]["attributes"]["value"]
    if len(value)!=3 or value[0]!="list" or not 1<=len(value[2])<=128:raise Reject("E_OBSERVERS")
    observations=[]
    for expr in value[2]:
        if len(expr)!=3 or expr[0]!="call" or expr[2]!=[]:raise Reject("E_OBSERVERS")
        fn=nodes[expr[1]]
        if fn["kind"]!="function" or fn["attributes"].get("module"):raise Reject("E_OBSERVERS")
        name=fn["attributes"]["name"]
        observations.append((name,fn["id"]))
    if len(set(observations))!=len(observations):raise Reject("E_OBSERVERS")
    return tuple(observations)

def menu(sites,edits,pending):
    forms=[form(["list","source"]+(["inspect","apply"] if pending else [])),form(["ask"],question="string")]
    if sites and edits<EDITS:
        edit=form(["edit"],site="integer",old="string",new="string")
        edit["properties"]["site"]["enum"]=list(range(1,sites+1))
        forms.insert(1,edit)
    return dict(oneOf=forms)

def decode(answer,schema):
    def unique(pairs):
        if len(pairs)!=len(dict(pairs)):raise ValueError()
        return dict(pairs)
    try:obj=json.loads(answer,object_pairs_hook=unique)
    except (TypeError,ValueError):return {}
    if type(obj)!=dict:return {}
    for branch in schema["oneOf"]:
        fields=branch["properties"]
        if set(obj)==set(fields) and all(type(obj[k]) is (int if f["type"]=="integer" else str)
                and ("enum" not in f or obj[k] in f["enum"]) for k,f in fields.items()):return obj
    return {}

class ReviewCopy:
    """One interaction, separate private work area. Apply only to a new review copy."""
    def __init__(self,exe,package,work,automatic=False):
        self.engine=Session(exe,package,observe=True)
        self.work=Path(work).resolve(strict=True)
        self.automatic=automatic
        self.pending=None
        self.edits=0
        self.closed=False

    def schema(self):
        if self.closed:raise Reject("E_CLOSED")
        return menu(len(self.engine.known),self.edits,self.pending is not None)

    def _checked(self):
        self.engine.current()
        if not self.pending:raise Reject("E_NO_PREVIEW")
        dest,digest,revision,receipt,args,report=self.pending
        if not dest.is_file() or sha256(dest.read_bytes()).digest()!=digest:raise Reject("E_EDIT_MISMATCH")
        return dest,revision,receipt,args,report

    def _observe(self):
        dest,revision,receipt,args,report=self._checked()
        if report is not None:return report
        s=self.engine
        calls=public_calls(json.loads(s.path.read_bytes()))
        result=json.loads(s.run("compare-revisions",s.path,s.revision,dest,revision,
                    *(x for name,key in calls for x in ("--case",name))))
        self._checked()
        if (result["format"]!="omnis-compare-revisions/1" or result["packageId"]!=s.package
            or result["beforeRevision"]!=s.revision or result["afterRevision"]!=revision
            or tuple((r["entry"],r["id"]) for r in result["results"])!=calls
            or result["checks"] or result["failed"]):raise Reject("E_COMPARISON")
        changed=[];same=[]
        for r in result["results"]:
            if r["changed"]:changed.append([r["entry"],r["before"],r["after"]])
            else:same.append([r["entry"],r["before"]])
        if result["changed"]!=len(changed):raise Reject("E_COMPARISON")
        report={"바뀜":changed,"유지":same}
        self.pending=(*self.pending[:-1],report)
        return report

    def act(self,action):
        s=self.engine
        if self.closed:raise Reject("E_CLOSED")
        s.current()
        if not action or decode(json.dumps(action),self.schema())!=action:raise Reject("E_TOOL")
        op=action["tool"]
        if op=="list":return s.list(True)
        if op=="source":return s.source()
        if op=="ask":
            if not action["question"].strip():raise Reject("E_QUESTION")
            self.closed=True
            self.pending=None
            return {"question":action["question"]}
        if op=="inspect":return self._observe()
        if op=="edit":
            # Even a rejected replacement invalidates the earlier choice.
            self.pending=None
            self.edits+=1
            ticket,args=s.propose(action["site"],action["old"],action["new"])
            draft=Session(s.exe,s.path)
            if draft.digest!=s.digest:raise Reject("E_REVISION")
            draft.calls=s.calls
            dest=self.work/f"proposal-{self.edits}.ons"
            revision=draft.save_copy(dest,ticket,args)
            self.pending=(dest,sha256(dest.read_bytes()).digest(),revision,ticket,args,None)
            try:
                reply={"미리보기":action["site"],"확정":"apply"}
                if self.automatic:reply.update(self._observe())
                return reply
            except Exception:
                self.pending=None
                raise
        if op!="apply":raise Reject("E_TOOL")
        dest,revision,receipt,args,_=self._checked()
        # Regenerate from the same ticket. Never publish a model-specified file.
        target=self.work/"reviewed.ons"
        saved=s.save_copy(target,receipt,args)
        self._checked()
        if saved!=revision or dest.read_bytes()!=target.read_bytes():raise Reject("E_EDIT_MISMATCH")
        self.closed=True
        return dict(revision=saved,ticket=receipt)

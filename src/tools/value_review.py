"""Optional host-side preview for projects with independent public behavior examples.
Model replies cannot supply expectations, revision, files, approval or publication.
"""
from dataclasses import dataclass
from hashlib import sha256
import json,re,tempfile
from pathlib import Path
from omnis_values import Session,Reject,form

def fingerprint(path):
    return sha256(Path(path).read_bytes()).hexdigest()

@dataclass(frozen=True)
class Observation:
    type:str
    state:str
    def __post_init__(self):
        if not self.type or not re.fullmatch("[0-9a-f]{64}",self.state):
            raise Reject("E_STATE")

@dataclass(frozen=True)
class Check:
    entry:str
    args:tuple[str,...]
    mode:str
    expected:Observation|None=None
    def __post_init__(self):
        if (self.mode not in ("변경","보존") or type(self.args) is not tuple or
            not self.entry or self.entry.startswith("--") or
            any(type(x) is not str or not x or "\0" in x for x in (self.entry,*self.args)) or
            (self.mode=="변경" and type(self.expected) is not Observation) or
            (self.mode=="보존" and self.expected is not None)):
            raise Reject("E_RULE")

def observations(run,image,checks):
    digest=fingerprint(image)
    args=["run-many",image,"--expect",digest]
    for c in checks:
        args.extend(["--case",c.entry])
        for x in c.args:args.extend(["--arg",x])
    data=json.loads(run(*args))
    if (data["format"]!="omnis-batch/1" or data["imageSha256"]!=digest
        or len(data["results"])!=len(checks)):raise Reject("E_BATCH")
    for case,r in zip(checks,data["results"],strict=True):
        if r["entry"]!=case.entry or r["args"]!=list(case.args):raise Reject("E_CASE")
        Observation(r["type"],r["state"])
    return data["results"]

class Review:
    """One host instance per interaction. The only public model action is respond()."""
    def __init__(self,exe,rules,package,revision,checks,*,scope=None):
        self.engine=Session(exe,package)
        if self.engine.revision!=revision:raise Reject("E_REVISION")
        self.rules=Path(rules).resolve(strict=True)
        self.hash=fingerprint(self.rules)
        self.checks=tuple(checks)
        if (any(type(c) is not Check for c in self.checks) or len(self.checks)>128 or
            len({(c.entry,c.args) for c in self.checks})!=len(self.checks)):raise Reject("E_CASE")
        self.scope=None if scope is None else frozenset(scope)
        self.sites=[]
        self.done=False

    def schema(self):
        if self.done:raise Reject("E_CLOSED")
        forms=[form(["list","source"]),form(["ask"],question="string")]
        if self.sites:
            preview=form(["preview"],site="integer",old="string",new="string")
            preview["properties"]["site"]["enum"]=list(self.sites)
            forms.append(preview)
        return {"oneOf":forms}

    def respond(self,action):
        if self.done:raise Reject("E_CLOSED")
        self.engine.current()
        if type(action) is not dict:raise Reject("E_TOOL")
        op=action.get("tool")
        if op=="ask" and set(action)=={"tool","question"} and type(action["question"]) is str and action["question"].strip():
            self.done=True
            return dict(question=action["question"])
        if op=="source" and len(action)==1:return self.engine.source()
        if op=="list" and len(action)==1:
            view=self.engine.list(True)
            if not any(c.mode=="변경" for c in self.checks):
                return dict(view,상태="변경할 기능과 기대 결과를 확인하세요.")
            self.sites=[i for i,item in enumerate(self.engine.known,1) if self.scope is None or
                        (item["statement"]["id"],item["at"]) in self.scope]
            return dict(view,검토가능=list(self.sites))
        if op!="preview" or set(action)!={"tool","site","old","new"}:raise Reject("E_TOOL")
        if not self.sites:raise Reject("E_UNAVAILABLE")
        if type(action["site"]) is not int or action["site"] not in self.sites:raise Reject("E_SCOPE")
        return self._preview(action)

    def _preview(self,action):
        if fingerprint(self.rules)!=self.hash:raise Reject("E_RULE")
        # All candidate files are temporary. A successful probe is not authority to publish.
        s=Session(self.engine.exe,self.engine.path)
        if s.digest!=self.engine.digest:raise Reject("E_REVISION")
        s.list()
        if s.known!=self.engine.known:raise Reject("E_REVISION")
        plan,args=s.propose(action["site"],action["old"],action["new"])
        with tempfile.TemporaryDirectory() as tmp:
            w=Path(tmp)
            target=w/"candidate.ons"
            revision=s.save_copy(target,plan,args)
            results=[]
            for i,p in enumerate((s.path,target)):
                image=w/f"{i}.obc"
                s.run("build",p,image)
                results.append(observations(s.run,image,self.checks))
            checks=[]
            for c,b,a in zip(self.checks,*results,strict=True):
                values=[b["type"],a["type"],b["state"],a["state"],c.mode,
                        c.expected.type if c.expected else "",c.expected.state if c.expected else ""]
                observed=s.run("run",self.rules,"검토::대조하기",
                        *[v for x in values for v in ("--arg",json.dumps(x,ensure_ascii=False))])
                passed=observed==("성공(참)" if c.mode=="변경" else "성공(거짓)")
                checks.append(dict(before=b,after=a,mode=c.mode,verdict=observed,passed=passed))
            s.current()
            if fingerprint(self.rules)!=self.hash:raise Reject("E_RULE")
        return dict(previewOnly=True,verifiedExamples=all(row["passed"] for row in checks),
                    checks=checks,plan=plan,revision=revision)

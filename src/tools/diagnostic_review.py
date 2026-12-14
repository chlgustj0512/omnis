"""Offer only verified, local feedback for a rejected change. Never supply an answer."""
import json,subprocess
from role_review import RoleReview
from omnis_values import Reject

HINTS={
    "integer":("old new","십진 정수만 써. 단위, 설명, 계산식은 빼."),
    "boolean":("old new","판정값은 true 또는 false로 써."),
    "stale":("old","이 위치의 기존 값이 달라. 목록에서 위치와 기존 값을 다시 확인해."),
    "unchanged":("new","기존 값과 같아. 요청을 확인하고 바뀌지 않는 항목은 빼."),
    "duplicate":("site","한 위치를 두 번 선택했어. 같은 위치의 변경을 하나로 합쳐."),
}

def explain_item(s,changes,doc):
    i=doc.get("item")
    if (doc.get("format")!="omnis-diagnostic/1" or doc.get("ok") is not False
        or doc.get("operation")!="plan-value" or doc.get("code")!="E_PATCH"
        or doc.get("packageId")!=s.package or doc.get("revision")!=s.revision
        or type(i)!=int or not 1<=i<=len(changes)):return
    site=changes[i-1]["site"]
    ref=s.known[site-1]
    reason,field=doc.get("reason"),doc.get("field")
    if (not isinstance(reason,str) or reason not in HINTS or field not in HINTS[reason][0].split()
        or type(doc.get("at"))!=int or doc["at"]!=ref["at"] or doc.get("kind")!=ref["kind"]
        or doc.get("id")!=ref["statement"]["id"] or doc.get("path")!=ref["statement"]["path"]
        or (reason in ("integer","boolean") and reason!=ref["kind"])):return
    return dict(error="E_PATCH",항목=i,site=site,필드=field,이유=reason,안내=HINTS[reason][1])

class Refusal(Reject):
    def __init__(self,doc):
        super().__init__(doc["code"])
        self.doc=doc

def diagnostic_runner(s):
    # Keep the frozen session's preconditions, argument serialization and publication.
    original=s.run
    def run(*args):
        if args[0]!="plan-value":return original(*args)
        s.current()
        s.calls.append("diagnose-value")
        p=subprocess.run([s.exe,"diagnose-value",*map(str,args[1:])],capture_output=True,timeout=30)
        s.current()
        if p.stderr or p.returncode not in (0,2,3):raise Reject("E_DIAGNOSTIC")
        if p.returncode==0:return p.stdout.decode("utf8").strip()
        try:doc=json.loads(p.stdout)
        except ValueError:raise Reject("E_DIAGNOSTIC") from None
        if (not isinstance(doc,dict) or doc.get("format")!="omnis-diagnostic/1"
            or doc.get("operation")!="plan-value" or doc.get("ok") is not False
            or doc.get("code") not in ("E_REVISION","E_PATCH","E_INDEX","E_TYPE","E_CONFLICT","E_ID","E_ARGUMENT","E_NAME","E_RESOURCE")):
            raise Reject("E_DIAGNOSTIC")
        raise Refusal(doc)
    return run

class DiagnosticReview(RoleReview):
    def __init__(self,*args,explain=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.explain=explain
        self.engine.run=diagnostic_runner(self.engine)

    def act(self,action):
        try:return super().act(action)
        except Refusal as error:
            self.pending=None
            if self.explain and action.get("tool")=="edit":
                detail=explain_item(self.engine,action["changes"],error.doc)
                if detail:return detail
            raise Reject(str(error)) from None

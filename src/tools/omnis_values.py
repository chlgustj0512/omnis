"""Single-revision adapter for the native ONS value editor. No model-supplied paths.
Run observations are explicitly supplied by the host, never read from a grading key.
"""
import json
from pathlib import Path
from hashlib import sha256
import subprocess

PROMPT="""옴니스 편집 도구로 요청한 값 한 곳만 바꿔. 다른 기능은 보존해. 응답당 JSON 도구 하나, 총 네 번, edit는 두 번 이내야. 처음 저장이 최종이야.
먼저 list로 문장 안의 값들을 찾아. 필요하면 uses로 각 값이 영향을 주는 기능과 현재 출력을 보고 source로 원문을 확인해. 위 세 도구는 tool만 써.
edit는 목록의 번호 site와 문자열 old, new를 써. 글자는 내용 그대로, 판정은 true 또는 false, 정수는 십진수로 적어. 위치가 여럿이어도 요청을 만족하는 곳이면 한 곳을 골라. 사용자의 선택이 꼭 필요하면 ask와 구체적인 question을 써."""
def form(menu,**fields):
    props={"tool":dict(type="string",enum=menu)}
    props.update({k:dict(type=v) for k,v in fields.items()})
    return dict(type="object",properties=props,required=list(props),additionalProperties=False)
SCHEMA=dict(oneOf=[form(["list","source","uses"]),form(["edit"],site="integer",old="string",new="string"),
                   form(["ask"],question="string")])

class Reject(ValueError):
    pass

def name(row):
    return (row.get("module")+"::" if row.get("module") else "")+row.get("name",row["path"])

def spelling(expr):
    k,v,*tail=expr
    if k=="unary" and v in ("+","-") and tail[0][0]=="integer":
        return ("-" if v=="-" and tail[0][1]!="0" else "")+tail[0][1]
    if k=="boolean" and type(v) is bool:return "true" if v else "false"
    if k in ("text","integer") and type(v) is str:return v
    raise Reject("E_TYPE")

class Session:
    def __init__(self,exe,package,observe=False):
        self.exe=Path(exe).resolve(strict=True)
        self.path=Path(package).resolve(strict=True)
        self.calls=[]
        self.observe=observe
        data=self.path.read_bytes()
        self.digest=sha256(data).digest()
        doc=json.loads(data)
        self.revision=doc["revision"]
        self.package=doc["packageId"]
        self.known=[]
        self.expanded=None
        self.saved=False

    def current(self):
        if sha256(self.path.read_bytes()).digest()!=self.digest:raise Reject("E_REVISION")

    def run(self,*args):
        self.calls.append(args[0])
        result=subprocess.run([self.exe,*map(str,args)],capture_output=True,timeout=30)
        if result.returncode:
            err=result.stderr.decode("utf8")
            for code in ["E_REVISION","E_PATCH","E_INDEX","E_TYPE","E_CONFLICT","E_EDIT_MISMATCH","E_ID","E_ARGUMENT","E_NAME"]:
                if " "+code+":" in err:raise Reject(code)
            raise RuntimeError(err)
        return result.stdout.decode("utf8").replace("\r\n","\n").removesuffix("\n")

    def list(self,expanded=False):
        self.current()
        if not self.known or (expanded and self.expanded is None):
            result=json.loads(self.run("value-sites",self.path,self.revision,*(["--uses"] if expanded else [])))
            self.current()
            if (result["revision"],result["packageId"])!=(self.revision,self.package):raise Reject("E_REVISION")
            if self.known and result["sites"]!=self.known:raise Reject("E_REVISION")
            self.known=result["sites"]
            if expanded:
                self.expanded={u["selected"]["id"]:[name(r) for r in u["affectedRoots"]
                    if r["id"]!=u["selected"]["id"]] for u in result["usage"]}
        rows=[]
        for i,item in enumerate(self.known,1):
            owner=item["owner"]
            row=dict(site=i,함수=name(owner),문장=item["statement"]["path"],순번=item["at"],
                     종류=item["kind"],값=spelling(item["before"]))
            if expanded:row["사용처"]=self.expanded[owner["id"]]
            rows.append(row)
        reply=dict(값목록=rows)
        if expanded and self.observe:
            reply["현재출력"]=self.run("run",self.path)
            reply["보존"]="요청한 기능 외의 출력은 유지"
            self.current()
        return reply

    def source(self):
        self.current()
        value=self.run("show",self.path)
        self.current()
        return dict(원문=value)

    def propose(self,site,old,new):
        self.current()
        if type(site) is not int or site<1 or site>len(self.known):raise Reject("E_SITE")
        if any(type(x) is not str or "\0" in x or len(x)>2048 for x in (old,new)):raise Reject("E_VALUE")
        try:
            old.encode("utf8");new.encode("utf8")
        except UnicodeError:raise Reject("E_VALUE") from None
        item=self.known[site-1]
        args=[item["statement"]["id"],item["at"],item["kind"],old,new]
        receipt=json.loads(self.run("plan-value",self.path,self.revision,*args))
        self.current()
        return receipt,args

    def save_copy(self,destination,receipt,args):
        if self.saved:raise Reject("E_ALREADY_SAVED")
        self.current()
        target=Path(destination)
        if target.exists():raise Reject("E_CONFLICT")
        expected=self.run("edit-value",self.path,self.revision,target,receipt["ticket"],*args)
        self.saved=True
        check=json.loads(self.run("verify-value",self.path,self.revision,target,receipt["ticket"],*args))
        self.current()
        if check!=dict(verified=True,count=1,revision=expected):raise Reject("E_EDIT_MISMATCH")
        return expected

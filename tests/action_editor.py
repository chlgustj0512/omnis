"""Controlled presentation of exact signed changes. Reuse the previous transaction and oracle."""
import unseen_edit as base
from item_actions import EXE,BEFORE,ROOT,OUT,PRIOR,Path,tempfile,checked,digest,wire,key,patch,json,label,files,inputs
from copy import deepcopy
from time import perf_counter

ARMS=("set","choice")
RULES={"set":base.RULE,
       "choice":base.RULE.replace("new(새 정수), at(1부터 세는 칸 번호)을 써.",
       "at(1부터 세는 칸 번호)을 써. 바꿀 값은 new(새 정수) 또는 delta(더할 양, 줄일 때 음수) 중 한 가지만 써. 증감 요청은 delta로 보내면 옴니스가 계산해.")}
SCHEMAS={a:deepcopy(base.SCHEMA)for a in ARMS}
SCHEMAS["choice"]["properties"]["delta"]={"type":"integer"}
def parse(arm,raw):
    try:
        v=json.loads(raw,object_pairs_hook=base.unique)
        if type(v)!=dict:return
        if v.get("tool")in ("list","source","ask"):return dict(tool=v["tool"])
        if v.get("tool")!="edit"or type(v.get("target"))!=str:return
        kind="delta"if arm=="choice"and "delta"in v else "new"
        if set(v)!={"tool","target","at","old",kind}:return
        if any(type(v[k])!=int or v[k].bit_length()>4096 for k in ("at","old",kind)):return
        return v
    except (ValueError,RecursionError,TypeError):return

def fixture(p,uid,names,roles,func,values,variant):
    base.fixture(p,uid,names,roles,func,values)
    src=p/"program.omni"
    code=src.read_text("utf8")
    helpers=[]
    for i,name in enumerate(names):
        original=f"{name}::{func}()"
        via=["첫자료","둘째자료"][i]
        if variant%2==0 or i==variant%2:
            code=code.replace(original,via+"()")
            j=i+4
            helpers.append(f"{j} 함수 {via} 모듈:앱 범위:공개\n{j}-1 출력 목록<정수>\n{j}-2 반환 {original}")
    extra="""
6 함수 확인 모듈:앱 범위:공개
6-1 출력 결과<정수,글자>
6-2 변수 수 종류:정수 값:0
"""
    for i,r in enumerate(roles,3):
        extra+=f"""6-{i} 반복 방식:각각 모음:{r}() 이름:대상{i}
6-{i}-1 조건 값:대상{i}<0
6-{i}-1-1 참일때
6-{i}-1-1-1 반환 실패("음수 항목")
6-{i}-1-2 거짓일때
6-{i}-1-2-1 바꾸기 대상:수 값:수+1
"""
    extra+="""6-5 반환 성공(수)
7 함수 검사기 모듈:앱 범위:공개
7-1 출력 결과<결과<정수,작업사유<글자>>,작업.시작실패>
7-2 상수 표 값:전파(작업.시작(확인()))
7-3 반환 성공(작업.기다림(표))
"""
    code+="\n".join(helpers)+extra
    if variant%3==1:code=code.replace("출력 ","output ")
    if variant%3==2:code=code.replace("반환 ","return ")
    src.write_bytes(code.encode())
    args=inputs(p);rows=base.json.loads(checked(EXE,"items",*args,"--context","1","2").stdout)["rows"]
    assert len(rows)==2
    for i,n in enumerate(names):
        entry,=[v for v in rows if v["alias"]==n]
        users={v["name"]for v in entry["consumers"]}
        assert {roles[i],"주함수","검사기","확인"}<=users and roles[1-i]not in users
    for n,expected in zip([*roles,"주함수"],[*values,sum(map(sum,values))]):
        assert json.loads(checked(BEFORE,"go",src,"앱::"+n,*args[1:]).stdout)==expected
    assert checked(BEFORE,"go",src,"앱::검사기",*args[1:]).stdout.decode().strip()==async_output(values)
def async_output(values):
    if any(v<0 for row in values for v in row):return '성공(실패(실행실패("음수 항목")))'
    return f'성공(성공({sum(map(len,values))}))'

class Editor(base.Editor):
    def apply(self,v):
        mode=v["tool"]
        if mode not in ("list","edit"):return super().apply(v)
        if files(self.p)!=self.snapshot:return dict(error="E_SNAPSHOT")
        args=inputs(self.p)
        if mode=="list":
            doc=self.cli("items",*args,"--context",1,128)
            if self.session and doc["session"]!=self.session:return dict(error="E_SNAPSHOT")
            if doc["moreSites"]or any(r["moreValues"] for r in doc["rows"]):return dict(error="E_PAGE")
            refs={label(r):r for r in doc["rows"]}
            if len(refs)!=len(doc["rows"]):return dict(error="E_AMBIGUOUS")
            self.refs=refs;self.session=doc["session"]
            return [dict(target=name,values=list(map(int,row["values"])),사용처=[
                        r["name"] for r in row["consumers"]])for name,row in refs.items()]
        if not self.session or v["target"]not in self.refs:return dict(error="list에서 target을 확인해")
        row=self.refs[v["target"]]
        delta=v.get("delta")
        if v["at"]<=0 or (delta==0 if delta is not None else v["new"]==v["old"]):return dict(error="칸 번호와 변경값 확인")
        verb,operand=("--add",delta)if delta is not None else ("--set",v["new"])
        tail=[*args,"--session",self.session,verb,row["site"],v["old"],operand,"--at",v["at"]]
        plan=self.cli("preview-items",*tail)
        if "error"in plan:return plan
        item,=plan["changes"]
        assert item["statement"]==row["statement"]and label(item)==v["target"]and item["position"]==v["at"]
        assert item["old"]==str(v["old"])and item["new"]==str(v["old"]+delta if delta is not None else operand)
        assert [r for r in plan["affectedRoots"]if r["unit"]==0]==row["consumers"]
        if delta is not None:assert item["delta"]==str(delta)
        assert self.cli("save-items",*tail,"--expect",plan["ticket"],"--out",self.w/"result")==plan
        return dict(status="saved",ticket=plan["ticket"],change=item)
    def async_run(self):
        start=perf_counter()
        p=checked(EXE,"run",self.w/"result/program.obc","앱::검사기")
        self.log.append(dict(command="run",rc=0,ms=round((perf_counter()-start)*1000,3)))
        return p.stdout.decode().strip()

before_grade=base.grade
raw_read=base.read
def signed_read(path):
    doc=raw_read(path)
    if path.suffix==".ons":
        node,=[n for n in doc["nodes"]if n["kind"]=="return"]
        values=node["attributes"]["value"][2]
        for i,entry in enumerate(values):
            negative=entry[:2]==["unary","-"]
            leaf=entry[2]if negative else entry
            assert (not negative or len(entry)==3)and len(leaf)==2 and leaf[0]=="integer"
            x=leaf[1]
            assert x==str(int(x))and int(x)>=(1 if negative else 0)
            if negative:values[i]=["integer","-"+x]
    return doc
def grade(editor,case):
    # ONS1 encodes negative literals as unary minus. Validate their exact form
    # and expose a one-to-one signed view only to the original comparison code.
    with patch.object(base,"read",signed_read):
        verdict=before_grade(editor,case)
    if verdict["saved"]:
        observed=editor.async_run()
        assert observed==async_output(verdict["observed"][:2])
        verdict["asyncResult"]=observed
        expected=[]
        for i in case["allow"]:
            change=[list(row)for row in case["values"]];change[case["side"]][i-1]+=case["delta"]
            expected.append([*change,sum(map(sum,change)),async_output(change)])
        assert verdict["complete"]==([*verdict["observed"],observed]in expected)
    return verdict
def episode(p,w,case,arm,model,respond):
    with patch.multiple(base,EXE=EXE,RULE=RULES[arm],Editor=Editor,parse=lambda s:parse(arm,s),grade=grade):
        return base.episode(p,w,case,arm,model,respond)

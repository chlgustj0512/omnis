"""Optional review layer. Extract limited textual evidence, then ask the Omnis program.
An unmatched phrase is not authority to choose a program location. No writes."""
from pathlib import Path
from unicodedata import normalize
import re
import json

HERE=Path(__file__).resolve().parent
ENTRY="변경확인::검토"
QUESTIONS={
    "target":"어느 기능의 값을 바꿀까요?",
    "position":"같은 값이 여러 번 나옵니다. 몇 번째 칸을 바꿀까요?",
    "value":"현재 값과 바꿀 값 또는 늘리거나 줄일 양을 정수로 알려 주세요.",
    "prior":"목록의 현재 값과 지정한 위치가 맞지 않습니다. 기존 값과 위치를 확인해 주세요.",
    "intent":"변경할 한 곳과 기존 값, 원하는 최종 값을 확인해 주세요."
}
RETRIES={"target":"요청에 적힌 기능과 사용처를 다시 대조해",
         "position":"요청에 적힌 순서와 실제 칸 번호를 다시 대조해",
         "value":"기존 값, 최종 값, 늘리거나 줄이는 양을 다시 확인해"}
ORDINAL=re.compile(r"(?<![\w+-])([0-9]+)\s*(?:번째|번\s*칸|번째\s*칸|(?:st|nd|rd|th)\b)",re.I)
NUMBER=re.compile(r"(?:영하\s*|영상\s*|[+-])?[0-9]+")
WORD=re.compile(r"[가-힣]+|[A-Za-z_]+")
PARTICLES=("에서만","에서는","으로는","에서","으로","만큼","만","의","에","을","를","이","가","은","는","과","와","쪽")

def wire(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":"))

def subjects(text,refs):
    # Exact addresses, or complete user words that distinguish a row by name/use.
    names=tuple(refs)
    exact=re.findall(r"[\w]+::[\w]+",text)
    if exact:
        matches=[k for k in names if any(x==k or any(x==k+p for p in PARTICLES)for x in exact)]
        return matches if len(set(exact))==1 else []
    clues={}
    for term in WORD.findall(text):
        if len(term)<2:continue
        variants=[term]+[term[:-len(p)]for p in PARTICLES if term.endswith(p)and len(term)-len(p)>=2]
        for token in variants:
            match=set()
            for key,row in refs.items():
                labels=[row["alias"],row["function"],*(v["name"]for v in row["consumers"])]
                if any(token in label for label in labels):match.add(key)
            if match:
                if len(match)<len(names):clues[token]=match
                break
    if not clues:return list(names)if len(names)>1 else []
    return [k for k in names if all(k in hits for hits in clues.values())]

def evidence(request,refs):
    text=normalize("NFC",request)
    targets=subjects(text,refs)
    values=list(map(int,refs[targets[0]]["values"]))if len(targets)==1 else []
    ordinal=ORDINAL.findall(text)
    remaining=ORDINAL.sub(" ",text)
    pos=int(ordinal[0])if len(ordinal)==1 and len(ordinal[0])<9 else 0
    modes=[]
    if ordinal:modes.append("at"if pos else "uncertain")
    for mode,pattern in [
        ("first",r"첫\s*(?:번째|째|칸|기록|번|회|값)|첫째|먼저\s*(?:나온|있는|열린)|맨\s*앞|\bfirst\b"),
        ("last",r"마지막|맨\s*끝|나중|뒤쪽|\blast\b"),
        ("any",r"아무\s*(?:거나|[가-힣]{1,5}나\b)|어느\s*(?:쪽|곳|칸|것|회차|상자)(?:이든|든)|상관없|\beither\b")]:
        if re.search(pattern,remaining,re.I):modes.append(mode)
    order="unique"if not modes else modes[0]if len(modes)==1 else "uncertain"
    # A numbered 칸 is absolute. A first or last matching occurrence is relative.
    if not ordinal and order in ("unique","first","last"):
        for k,name in enumerate(["첫","두","세","네","다섯","여섯","일곱","여덟","아홉","열"],1):
            if re.search(r"(?<![가-힣])"+name+r"\s*번째\s*칸",remaining):order="at";pos=k;break
        if re.search(r"(마지막|맨\s*끝)\s*칸",remaining):order="at";pos=len(values)
        if re.search(r"(첫|맨\s*앞)\s*칸",remaining):order="at";pos=1
    numbers=list(NUMBER.finditer(remaining))
    digits=[m.group().replace("영하","-").replace("영상","").replace(" ","")for m in numbers]
    if any(not re.fullmatch(r"[+-]?\d{1,1000}",x)for x in digits):return [targets,values,[],"unclear",order,pos]
    nums=list(map(int,digits))
    op="unknown"
    if len(nums)==2:
        tail=remaining[numbers[1].end():]
        between=remaining[numbers[0].end():numbers[1].start()]
        if (re.match(r"\s*(?:[가-힣]{0,5})?(?:으로|로)",tail)
                or re.search(r"\bto\s*$|→\s*$|->\s*$",between,re.I)
                or re.match(r"\s*[가-힣]{0,4}(?:였어|였는데|입니다)",tail)):
            op="set"
        elif re.search(r"추가|더해|더하|더\s|늘려|늘리|증가|보태|올려|더\s*넣",tail):op="add"
        elif re.search(r"빼|줄여|줄이|감소|적게|덜\s|내려",tail):op="sub"
    if re.search(r"\d[.,:/]\d|\d\s*[%％]|\d[eE][+-]?\d|지\s*마(?:세요|라|요|[.?!\s]|$)|지\s*말|조회만|확인만|취소|변경하지|\b(?:not|except|cancel|never)\b",remaining,re.I):
        op="unclear"
    return [targets,values,nums,op,order,pos]

def evaluate(invoke,proof,change):
    args=[*proof,change["target"],[change["old"],change["new"],change["at"]]]
    flags=[part for value in args for part in ("--arg",wire(value))]
    # Do not send an incomplete list to the VM when the Windows command would be too large.
    if sum(len(x.encode("utf-16-le"))//2+x.count('"')+x.count("\\")+4 for x in flags)>29500:
        return ["ask","intent"]
    decision=invoke("run",HERE/"intent.obc",ENTRY,*flags)
    if decision==["review"]:return decision
    if (type(decision)!=list or len(decision)!=2 or decision[0]not in ("ask","retry")
        or decision[1]not in (QUESTIONS if decision[0]=="ask"else RETRIES)):
        raise ValueError("E_DECISION")
    return decision

def clarification(field,proof,refs):
    choices=[]
    if field=="target":
        choices=[dict(target=k,uses=[r["name"]for r in row["consumers"]])for k,row in refs.items()]
    if field=="position"and proof[2]:
        choices=[i for i,v in enumerate(proof[1],1)if v==proof[2][0]]
    return dict(status="ask",origin="omnis",field=field,question=QUESTIONS[field],choices=choices)

class Clarify:
    guarded=True
    def tools(self):
        return []if self.closed else ["list","source","edit","ask"]
    def run(self,request,respond,rule=None):
        self.user_request=request
        return super().run(request,respond,*([]if rule is None else [rule]))
    def review(self,a):
        if not self.guarded or not self.session or not self.refs:return super().review(a)
        proof=evidence(self.user_request,self.refs)
        def invoke(*args):
            result=self.native(*args)
            self.log[-1]["command"]="intent"
            return result
        result=evaluate(invoke,proof,a)
        if result[0]=="ask":return clarification(result[1],proof,self.refs)
        if result[0]=="retry":return dict(error=RETRIES[result[1]],field=result[1],origin="omnis")
        return super().review(a)

"""An untrusted reader can quote text. Only verified, complete frames reach the existing editor."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from unicodedata import normalize
if __name__=="__main__":
    sys.dont_write_bytecode=True
import omnis_successor as editor
from omnis_successor import core,need

HERE=Path(__file__).resolve().parent
FIELDS=("대상","기준","이전","이후")
PROMPT="""수정 요청에서 네 부분을 원문 그대로 복사합니다.
대상은 바꿀 사용처 이름입니다. 조사는 빼고, 별칭::함수는 통째로 씁니다.
기준은 적용 조건 전체입니다. 두 조건이나 제외하는 조건이 있으면 모두 이어서 복사합니다.
이전과 이후는 바꾸기 전과 후의 값입니다. 단위까지 복사합니다. 수량 조건의 숫자를 금액으로 쓰지 마세요.
어느 부분인지 모르면 그 항목은 빈 문자열로 둡니다. 코드나 설명은 쓰지 마세요."""
SCHEMA=dict(type="object",properties={s:dict(type="string") for s in FIELDS},
            required=list(FIELDS),additionalProperties=False)
ROUTES=("original","local","always","fallback")
HEAD=r"(?P<text>.+?)\s+(?P<old>0|[1-9][0-9]{0,99})(?P<unit>[A-Za-z가-힣]{1,32})"
NEXT=r"(?P<new>0|[1-9][0-9]{0,99})(?P=unit)"
MOVE=r"(?P<verb>고쳐|바꿔|변경해|조정해|낮춰|올려|내려|높여|줄여|늘려|맞춰|해)"
END=r"(?:\s*(?:주세요|줘요|줘|줄래|주실래요))?[.!?]?"
PATTERNS=(editor.TAIL,
    re.compile(HEAD+r"(?:에서|을|를|인 걸| 받던 걸| 하던 걸| 쓰던 걸|이던 걸|이던 값을| 대신| 말고| →)\s*"+NEXT+r"(?:으로|로)\s*"+MOVE+END),
    re.compile(HEAD+r"(?: 대신| 말고)\s*"+NEXT+r"(?:만|씩)?\s*(?:움직이게|받게|쓰게|주게|걸리게|들게|되게)\s*(?P<verb>해)"+END))
def frame(q):
    for p in PATTERNS:
        m=p.fullmatch(q)
        if m:
            return m

def messages(q):
    return [dict(role="system",content=PROMPT),dict(role="user",content=q)]

def decode(reply):
    if type(reply)!=str or len(reply)>4096:
        return None
    try:
        obj=json.loads(reply,object_pairs_hook=core.unique)
    except (TypeError,ValueError,RecursionError):
        return None
    if type(obj)!=dict or set(obj)!=set(FIELDS) or any(type(x)!=str for x in obj.values()):
        return None
    return [obj[k] for k in FIELDS]

def check(invoke,image,name,*objects):
    return invoke("run",image.with_name("구절검사.obc"),"구절::"+name,
                  *[v for x in objects for v in ("--arg",core.wire(x))])

def frame_info(folder,q,image,invoke,quote):
    args=core.flags(folder)
    listing=invoke("literals",*args,"--context",1,128)
    editor.check_registration(folder,listing,editor.bindings(folder))
    meta=core.read(folder/"goals.json")
    binding=editor.choices.bound_target(q,listing,meta["roles"])
    if binding is False:
        return core.hold("shared-or-unknown")
    targets,signals=core.signals(q,meta,core.discover(meta,listing))
    side,_=core.native(invoke,image,"구분",q,q,q,targets,[[],[],[],[]])
    if not side:
        return core.ask("ask-target")
    role=meta["roles"][side-1]
    if binding and binding["role"]!=role:
        return core.hold("scope")
    target=max(targets[side-1],key=len)
    tail=frame(q)
    if not tail or not q.startswith(target):
        return core.ask("ask-basis")
    rest=tail["text"][len(target):]
    prefix=editor.choices.ROLE.match(rest)
    detail=prefix and editor.DETAIL.fullmatch(rest[prefix.end():])
    if not detail:
        return core.ask("ask-basis")
    phrase=detail["phrase"]
    old,new,unit=tail["old"],tail["new"],tail["unit"]
    if old==new or (int(new)<int(old) and tail["verb"] in ("올려","인상해","늘려","높여")) or (
            int(new)>int(old) and tail["verb"] in ("내려","인하해","줄여","낮춰")):
        return core.hold("direction")
    alias=meta["names"][side-1]
    link,=[r for r in core.read(folder/"omnis.lock")["imports"] if r["alias"]==alias]
    pkg,=[p for p in folder.glob("*.ons") if core.read(p)["packageId"]==link["packageId"]]
    report=editor.dictionary(pkg,phrase,invoke)
    if report["revision"]!=link["revision"] or report["output"]!=unit or [a["name"] for a in report["axes"]]!=meta["axes"]:
        return core.hold("units")
    x,y=[a["words"] for a in report["axes"]]
    rule=check(invoke,image,"판정하기",phrase,x,y,report["rule"])
    known=editor.choices.evidence(phrase,report["axes"])
    if rule<0 or len(known)>1 or (known and rule and rule not in known):
        return core.hold("conflict")
    rule=rule or next(iter(known),0)
    if rule not in (1,2,3,4):
        return core.ask("ask-basis")
    if "기본" in detail[0] and rule!=1:
        return core.hold("conflict")
    explicit=[k for k,r in enumerate(signals,1) if r]
    if explicit and explicit!=[rule]:
        if rule!=4 or len(explicit)!=1 or not editor.product(phrase,report["axes"],explicit[0],signals):
            return core.hold("conflict")
    accepted=[[target,tail["text"][:len(target)+prefix.end()].strip()],
              [phrase,detail[0]],[old+unit,old],[new+unit,new]]
    if quote is None:
        quote=[a[0] for a in accepted]
    if (type(quote)!=list or len(quote)!=4 or any(type(x)!=str or not x or x not in q for x in quote)
            or check(invoke,image,"대조하기",quote,accepted)!="참"):
        return core.hold("quote")
    normalized=["한 번만",x[0]+"당",y[0]+"당",x[0]+"당 "+y[0]+"당"][rule-1]
    canonical=f"{target}은 {normalized} {old}{unit}에서 {new}{unit}로 바꿔 줘."
    return dict(status="frame",quote=quote,text=canonical,rule=rule,role=role,old=old,new=new,
                basis=phrase,package=link["packageId"],function=report["functionId"])

def review(folder,q,image,invoke,mode="local",respond=None,*,proof=None,out=None):
    """Single-use quote, stateless approval. Saving never contacts a model."""
    need(mode in ROUTES and (proof is None)==(out is None),"E_OPTIONS")
    if type(q)!=str or len(q)>512 or q!=normalize("NFC",q) or any(ord(ch)<32 for ch in q):
        return core.hold("text")
    files=editor.snapshot(folder)
    if out is not None:
        need(type(proof)==dict and set(proof)=={"key","quote","reader"},"E_PROOF")
        reader=proof["reader"]
        need(reader in (("original",mode) if mode in ("fallback","local") else (mode,)),"E_READER")
    else:
        reader=mode
    if reader=="original" or (out is None and reader in ("fallback","local")):
        r=editor.edit(folder,q,image,invoke,[])
        if r["status"]=="review":
            reader="original"
        elif reader=="original" or r["status"]!="ask":
            return r
    info=None
    if reader!="original":
        quote=None
        if reader!="local":
            if out is None:
                need(respond is not None,"E_READER")
                quote=decode(respond(messages(q),SCHEMA))
            else:
                quote=proof["quote"]
            if quote is None:
                return core.hold("shape")
        info=frame_info(folder,q,image,invoke,quote)
        if info["status"]!="frame":
            return info
        r=editor.edit(folder,info["text"],image,invoke,[])
        if r["status"]!="review":
            return r
        row,=r["review"]["plan"]["changes"]
        need((r["intent"]["role"],r["intent"]["rule"])==(info["role"],info["rule"])
             and [row[k] for k in ("packageId","functionId","old","new")]==
             [info[k] for k in ("package","function","old","new")],"E_SCOPE")
    need(files==editor.snapshot(folder),"E_STALE")
    quote=info["quote"] if info else None
    key=sha256(core.wire(["omnis-quote/1",mode,reader,q,quote,r["key"]]).encode()).hexdigest()
    ticket=dict(key=key,reader=reader,quote=quote)
    if out is not None:
        need(ticket==proof,"E_EXPECT")
        r=editor.edit(folder,info["text"] if info else q,image,invoke,[],expected=r["key"],out=out)
        need(r["status"]=="saved","E_SAVE")
    r.pop("key")
    return dict(r,proof=ticket,request=q,phrase=info["basis"] if info else r["intent"]["evidence"][1][0])

def main():
    parser=argparse.ArgumentParser(description="등록한 단위로 문장을 읽고 검토한 변경을 새 사본에 저장합니다.")
    parser.add_argument("folder",type=Path)
    parser.add_argument("request")
    parser.add_argument("--expect")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--json",action="store_true")
    opt=parser.parse_args()
    def invoke(*items):
        p=subprocess.run([HERE/"omnis.exe",*map(str,items)],capture_output=True,timeout=40)
        need(not p.returncode,p.stderr.decode())
        value=p.stdout.decode().strip()
        return value if value in ("참","거짓") else json.loads(value)
    try:
        if opt.out is not None:
            need(opt.expect,"E_EXPECT")
        r=review(opt.folder,opt.request,HERE/"근거확장.obc",invoke)
        if opt.expect is not None:
            need(opt.out and r.get("proof",{}).get("key")==opt.expect,"E_EXPECT")
            r=review(opt.folder,opt.request,HERE/"근거확장.obc",invoke,proof=r["proof"],out=opt.out)
        if opt.json:
            print(core.wire(r))
        elif "review" in r:
            row,=r["review"]["plan"]["changes"]
            print(r["intent"]["role"],r["phrase"],row["old"],"→",row["new"],r["intent"]["dimensions"]["output"])
            for x,y in zip(r["review"]["contract"]["cases"],r["review"]["results"],strict=True):
                print(x["entry"],*x["args"],x["before"],"→",y["actual"])
            print("저장한 사본" if opt.out else "검토값",opt.out or r["proof"]["key"])
        else:
            print(r.get("question","보류"),r["reason"])
        return 0 if "review" in r else 1
    except (ValueError,KeyError,IndexError,RuntimeError,OSError,TypeError,subprocess.SubprocessError) as exc:
        print("저장 중단",exc,file=sys.stderr)
        return 2
if __name__=="__main__":
    sys.exit(main())

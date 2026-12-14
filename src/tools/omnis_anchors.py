"""An optional review path. Verify both the request and the chosen source token.
Keep the old editor in charge of identity, units, behavior and publication."""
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
import omnis_phrases as ph
from omnis_phrases import core,editor,need,HERE

PARTICLE=re.compile(r"^([\w:]+?)(에서는|에는|에서만|에만|쪽은)(?=\s)")
PAST=re.compile(ph.HEAD+r" (?P<link>주던 걸|내던 걸|들던 걸|걸리던 걸|지급하던 걸)\s*"+
                ph.NEXT+r"(?:으로|로)\s*"+ph.MOVE+ph.END)
def digest(text):
    return sha256(text.encode("utf8")).hexdigest()

def parse_request(q,meta,index):
    """Only two closed sets of connectors can change. Preserve all other input."""
    prefix=PARTICLE.match(q)
    roletext=q
    shift=0
    if prefix:
        roletext=prefix[1]+"은"+q[prefix.end():]
        shift=prefix.end()-len(prefix[1])-1
        original,_=core.signals(q,meta,index)
        if any(original):
            return None
    matches,_=core.signals(roletext,meta,index)
    candidates=[(i,w) for i,words in enumerate(matches) for w in words if roletext.startswith(w)]
    if len(candidates)!=1 or sum(bool(v) for v in matches)!=1:
        return None
    side,target=candidates[0]
    if prefix and target!=prefix[1]:
        return None
    tail=ph.frame(roletext)
    clean=roletext
    if not tail:
        tail=PAST.fullmatch(roletext)
        if not tail:
            return None
        clean=roletext[:tail.end("unit")]+"에서 "+roletext[tail.start("new"):]
    head=tail["text"]
    article=editor.choices.ROLE.match(head[len(target):])
    if not article:
        return None
    start=len(target)+article.end()
    detail=editor.DETAIL.fullmatch(head[start:])
    if not detail:
        return None
    # Quote even the words surrounding the narrow basis, e.g. an exclusion.
    # The user's numbers are located by parse offsets, never by first match.
    ranges=[(0,len(target)),(start+shift,len(head)+shift),
            (tail.start("old")+shift,tail.end("unit")+shift),
            (tail.start("new")+shift,tail.end("new")+len(tail["unit"])+shift)]
    if [q[a:b] for a,b in ranges]!=[target,detail[0],tail["old"]+tail["unit"],tail["new"]+tail["unit"]]:
        return None
    return dict(clean=clean,ranges=ranges,role=meta["roles"][side],old=tail["old"],new=tail["new"])

def request_evidence(invoke,q,frame):
    args=["spans","--text",q,"--expect-sha256",digest(q),"--context",5]
    for a,b in frame["ranges"]:
        args+=["--quote",len(q[:a].encode()),len(q[:b].encode()),q[a:b]]
    proof=invoke(*args)
    need(proof["coordinates"]=="text" and proof["fileSha256"]==digest(q)
         and [v["text"] for v in proof["results"]]==[q[a:b] for a,b in frame["ranges"]],"E_REQUEST")
    return proof

def source_evidence(invoke,folder,listing,row):
    """Restricted to registered flat integer sites. Verify the entire token sequence."""
    site,=[v for v in listing["rows"] if v["site"]==row["site"]]
    for key in ("alias","functionId","statement","length"):
        need(site[key]==row[key],"E_SITE")
    i=row["position"]-1
    need(0<=i<site["length"] and site["paths"][i]==row["literalPath"] and site["values"][i]==row["old"],"E_PATH")
    pkg,=[p for p in folder.glob("*.ons") if core.read(p)["packageId"]==row["packageId"]]
    node=row["statement"]["id"]
    location=invoke("locate",pkg,"--tokens",node)
    line,=location["statements"]
    numbers=[t for t in line["tokens"] if t["kind"]=="number"]
    need(line["id"]==node and [t["value"] for t in numbers]==site["values"],"E_SOURCE")
    token=numbers[i]
    report=invoke("spans",pkg,"--within",node,"--expect-sha256",location["fileSha256"],"--context",24,
                  "--quote",token["begin"],token["end"],row["old"])
    need(report["scope"]["id"]==node and report["packageId"]==row["packageId"] and all(
        report[k]==location[k] for k in ("revision","coordinates","decodedSha256","fileSha256")),"E_LOCATION")
    return report

def review(folder,q,image,invoke,*,proof=None,out=None):
    need((proof is None)==(out is None),"E_OPTIONS")
    if type(q)!=str or not q or len(q)>512 or normalize("NFC",q)!=q or any(ord(ch)<32 for ch in q):
        return core.hold("text")
    files=editor.snapshot(folder)
    listing=invoke("literals",*core.flags(folder),"--context",1,128)
    editor.check_registration(folder,listing,editor.bindings(folder))
    meta=core.read(folder/"goals.json")
    index=core.discover(meta,listing)
    frame=parse_request(q,meta,index)
    if not frame:
        targets,_=core.signals(q,meta,index)
        return core.ask("ask-basis" if sum(bool(x) for x in targets)==1 else "ask-target")
    request=request_evidence(invoke,q,frame)
    r=ph.review(folder,frame["clean"],image,invoke)
    if r["status"]!="review":
        return r
    row,=r["review"]["plan"]["changes"]
    need(listing["session"]==r["review"]["plan"]["session"] and frame["role"]==r["intent"]["role"]
         and (row["old"],row["new"])==(frame["old"],frame["new"]),"E_SCOPE")
    source=source_evidence(invoke,folder,listing,row)
    need(files==editor.snapshot(folder) and source["engine"]==request["engine"],"E_STALE")
    evidence=dict(request=request,source=source)
    key=digest(core.wire(["omnis-anchors/1",q,frame["clean"],evidence,files,r["proof"]]))
    ticket=dict(key=key)
    if out is not None:
        need(proof==ticket,"E_EXPECT")
        saved=ph.review(folder,frame["clean"],image,invoke,proof=r["proof"],out=out)
        need(saved["status"]=="saved" and saved["review"]==r["review"],"E_SAVE")
        r=saved
    return dict(r,request=q,proof=ticket,evidence=evidence)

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
            info=r["evidence"]
            print("요청 근거",*[item["text"] for item in info["request"]["results"]],sep=" | ")
            item,=info["source"]["results"]
            print("원문",row["alias"],row["statement"]["id"],row["literalPath"])
            print(item["left"]+"【"+item["text"]+"】"+item["right"])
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

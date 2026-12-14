"""Bind a verified pair of spans to the original user request and registered input IDs."""
from hashlib import sha256
from pathlib import Path
import re

IMAGE = Path(__file__).resolve().with_name('적용범위.obc')
import omnis_successor as editor

core, need = editor.core, editor.need
MARKER = re.compile(r"관계\s*없|상관\s*없|무관|제외|빼고|말고|무시|불문|아니|않고")
SUFFIXES = ("횟수","일수","개수","시간","거리","기간","수")


def names(axis):
    # Only the registered spelling, a single count suffix boundary, and
    # registered words. Do not collapse arbitrary whitespace or guess nouns.
    full = axis["name"]
    labels = [full, *axis["words"]]
    for suffix in SUFFIXES:
        if full.endswith(suffix) and full != suffix:
            labels.extend([full[:-len(suffix)]+" "+suffix,suffix] if suffix!="수" else
                          [full[:-len(suffix)]+" "+suffix])
            break
    return list(dict.fromkeys(labels))


def separate(invoke, image, phrase, axes):
    if (not phrase or len(phrase)>128 or phrase.strip()!=phrase or "  " in phrase
            or len(axes)!=2 or not all(0<len(a["words"])<=16 for a in axes)
            or not all(re.fullmatch("[가-힣A-Za-z]+",word)
                       for axis in axes for word in [axis["name"],*axis["words"]])):
        return None
    cuts = [i for i,c in enumerate(phrase) if c==" "]
    if not 1<=len(cuts)<=10:
        return None
    parts = [(phrase[:i],phrase[i+1:]) for i in cuts]
    args = (phrase,*(a["words"] for a in axes),*(names(a) for a in axes),
            [a for a,b in parts],[b for a,b in parts])
    need(sha256(image.read_bytes()).hexdigest()==EXPECTED,"E_QUALIFIER_IMAGE")
    result = invoke("run",image,"표현::적용범위",*[v for x in args for v in ("--arg",core.wire(x))])
    if result==[]:
        return None
    need(type(result)==list and len(result)==3 and all(type(x)==int for x in result),"E_QUALIFIER")
    rule,n,which = result
    need(rule in (2,3) and 1<=n<=len(parts) and which in (1,2),"E_QUALIFIER")
    pair=parts[n-1]
    return dict(rule=rule, active=pair[which-1], ignored=pair[2-which], activeFirst=which==1)


def qualify(folder,frame,request,meta,invoke,image,ph):
    full = request["results"][1]["text"]
    if not MARKER.search(full):
        return None
    detail = editor.DETAIL.fullmatch(full)
    if not detail or detail.start("phrase") or "기본" in full or "매번" in full:
        return core.ask("ask-basis")
    phrase = detail["phrase"]
    side = meta["roles"].index(frame["role"])
    alias = meta["names"][side]
    link, = [v for v in core.read(folder/"omnis.lock")["imports"] if v["alias"]==alias]
    pkg, = [p for p in folder.glob("*.ons") if core.read(p)["packageId"]==link["packageId"]]
    report = editor.dictionary(pkg,phrase,invoke)
    axes = report["axes"]
    need(report["revision"]==link["revision"] and [a["name"] for a in axes]==meta["axes"],"E_REGISTRATION")
    result = separate(invoke,image,phrase,axes)
    if result is None:
        return core.ask("ask-basis")
    rule = result["rule"]
    known = editor.choices.evidence(phrase,axes)
    if (report["rule"] not in (0,rule) or report["excluded"] not in (0,4-rule)
            or known-set([rule])):
        return core.hold("conflict")
    tail = ph.frame(frame["clean"])
    need(tail and tail["text"].endswith(full),"E_SCOPE")
    at = tail.end("text")-len(full)
    # The original frame and both inputs remain part of the approval proof.
    # Only the verified positive term is used to select a coefficient.
    cleaned = frame["clean"][:at]+result["active"]+frame["clean"][at+len(phrase):]
    start,stop = request["results"][1]["byteRange"]
    left = result["active"] if result["activeFirst"] else result["ignored"]
    split = start+len(left.encode())
    end = start+len(phrase.encode())
    need(start<split<split+1<end<=stop,"E_RANGE")
    proof = dict(result,phrase=phrase,byteRanges=[[start,split],[split+1,end]],
                 inputId=axes[rule-2]["id"],excludedId=axes[3-rule]["id"],
                 package=report["package"],revision=report["revision"],dictionary=report["dictionary"],
                 function=report["functionId"],engine=EXPECTED)
    return dict(status="qualified",clean=cleaned,condition=proof)


def confirm(condition,intent,change):
    doc=intent["dimensions"]
    k=condition["rule"]
    need(intent["rule"]==k and change["packageId"]==condition["package"]==doc["package"]
         and change["functionId"]==condition["function"]==doc["functionId"]
         and condition["revision"]==doc["revision"] and condition["dictionary"]==doc["dictionary"]
         and condition["inputId"]==doc["axes"][k-2]["id"] and condition["excludedId"]==doc["axes"][3-k]["id"]
         and condition["inputId"]!=condition["excludedId"],"E_QUALIFIER_MISMATCH")

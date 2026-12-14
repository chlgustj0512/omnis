"""Conservative binding of Korean change and protection clauses to observed public roles.
Returns only evidence spans from the request. Never constructs an edit, target id or value.
"""
import re
from os.path import commonprefix
from unicodedata import normalize

# Particles are matched on the whole word. "동부" must not match "동부지점".
PART=r"(?:쪽(?:에서만|에만|으로|은|는|을|만|에)?|에서만|에만|만큼은|만은|만|에서|에게|이랑|랑|으로|은|는|을|를|의|에|이|가|와|과|도|엔|에도|에선|만을|만큼|용|로)?"
VERB=r"(?:바[꾸꿔]|고[쳐치]|늘[려리]|줄[여이]|올[려리]|내[려리]|낮[춰추]|높[여이]|조정|적용|인상|인하|수정|변경|더[해하]|추가하|갱신|설정|올라가|내려가|맞[춰추])"
CHANGE=re.compile(r"(?<!\w)"+VERB)
KEEP=re.compile(r"(?:그대로|유지|보존|제외|빼고|말고|지우지|건드리지|건들지|손대지|"+
                VERB+r"(?:하)?지)\s*(?:말고|말아|마|않|말라|말아줘)?")
STOP=re.compile(r"취소|철회|보류|아니[고라]|아닌|번복|대신|(?:어느|한)\s*쪽|중\s*(?:한쪽|어느)|혹은|또는|둘\s*다|전부|모두|"
                r"(?:그대로|유지|보존|제외)[가-힣 ]{0,6}(?:말|않|마|아니)|"
                r"(?<!\w)(?:안|못)\s*"+VERB+r"|하지\s*말아야|필요\s*없|하지\s*않아도|말지\s*말|"
                r"(?:지|진)\s*(?:마|말|않)(?!고)|[?？]|(?:하는|할|한다면|하면)\s*(?:경우|때|어때)")
NEGATIVE=re.compile(r"(?:지|진)\s*(?:말|않|마)|(?<!\w)안\s")


def spans(text,terms):
    matches={}
    for role,names in terms.items():
        for word in names:
            for m in re.finditer(r"(?<![\w:])"+re.escape(word)+PART+r"(?![\w:])",text):
                matches.setdefault(m.span(),set()).add(role)
    if not matches or any(len(v)!=1 for v in matches.values()):
        return []
    out=sorted((a,b,next(iter(v))) for (a,b),v in matches.items())
    if any(a<end for (_,end,_),(a,_,_) in zip(out,out[1:])):
        return []
    return out


def evidence(fragment):
    kept=bool(KEEP.search(fragment))
    remaining=KEEP.sub(" ",fragment)
    if NEGATIVE.search(remaining):
        return "conflict"
    changed=bool(CHANGE.search(remaining))
    if kept and changed:
        return "conflict"
    return "keep" if kept else "change" if changed else None


def resolve(text,roles,full_names,aliases=None):
    if not text.strip() or normalize("NFC",text)!=text or STOP.search(text):
        return None
    labels=[name.split("::")[-1] for name in roles]
    if len(labels)!=2 or len(set(labels))!=2 or not all(labels):
        return None
    terms={k:{v} for k,v in zip(roles,labels)}
    common=commonprefix([s[::-1] for s in labels])
    for n in range(2,min(len(common),min(map(len,labels))-2)+1):
        for role,label in zip(roles,labels):
            terms[role].add(label[:-n])
    hits=spans(text,terms)
    if "::" in text:
        named=spans(text,{name:{name} for name in full_names})
        if text.count("::")!=1 or len(named)!=1 or evidence(text)!="change":
            return None
        a,b,name=named[0]
        # A bare qualified name does not prove an unrelated use. The caller
        # checks an additional role mention against the actual package map.
        if hits and (not aliases or any(k!=aliases.get(name.split("::")[0]) for _,_,k in hits)):
            return None
        return None,name,[(a,b,text[a:b])]
    if not hits:
        return None
    before=evidence(text[:hits[0][0]])
    decision={}
    for i,(a,b,role) in enumerate(hits):
        rest=text[b:hits[i+1][0] if i+1<len(hits) else None]
        action=evidence(rest)
        if i==0 and before:
            if len(hits)>1 or (action and action!=before):
                return None
            action=before
        if action not in ("keep","change") or decision.get(role,action)!=action:
            return None
        decision[role]=action
    targets=[k for k,v in decision.items() if v=="change"]
    if len(targets)!=1:
        return None
    return targets[0],None,[(a,b,text[a:b]) for a,b,_ in hits]

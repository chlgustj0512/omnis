"""Only unresolved, whole quantity phrases enter the optional Omnis reader."""
from hashlib import sha256
import re

# A previously recognized axis can describe one complete half of a product.
# The Omnis module must prove this for the exact span before accepting it.
PARTIAL_PRODUCT=5


def read_basis(invoke, image, core, need, detail, report, signals):
    phrase=detail["phrase"]
    terms=[a["words"] for a in report["axes"]]
    groups=[(k,t) for k,items in enumerate(signals,1) for t in items]
    if report["rule"] or report["excluded"] or len(groups)>1:
        return 0,False
    # No omissions inside the phrase, no normalization of names, no
    # drop of negative context or of a frequency word before the phrase.
    if not detail[0].startswith(phrase) or "기본" in detail[0]:
        return 0,False
    if not phrase or len(phrase)>128 or phrase!=phrase.strip() or "  " in phrase:
        return 0,False
    if not all(0<len(row)<=16 and len(set(row))==len(row) and
               all(re.fullmatch(r"[A-Za-z가-힣]+",s) for s in row) for row in terms):
        return 0,False
    if re.search(r"제외|관계없이|무관|상관없이|말고|빼고|아니|않|제외하고|대신|하지 마|매번",detail[0]):
        return 0,False
    cuts=[i for i,c in enumerate(phrase) if c==" "]
    if len(cuts)>8:
        return 0,False
    direct,token=groups[0] if groups else (0,"")
    args=(phrase,*terms,[phrase[:i] for i in cuts],[phrase[i+1:] for i in cuts],direct,token)
    engine=image.with_name("수량표현.obc")
    need(sha256(engine.read_bytes()).hexdigest()==BASIS_SHA,"E_BASIS_IMAGE")
    result=invoke("run",engine,"표현::판독",*[a for v in args for a in ("--arg",core.wire(v))])
    need(type(result) is int and -1<=result<=PARTIAL_PRODUCT,"E_BASIS_VALUE")
    if result==PARTIAL_PRODUCT:
        need(direct in (2,3) and token and token in phrase,"E_BASIS_PRODUCT")
        return 4,True
    return result,False

"""A post-experiment veto for two package aliases. Never grants write permission."""
from os.path import commonprefix


def question(request, refs, target, signals):
    """Return an extra question or None. Call after native listing, before review.
    Absence of a question is not consent or proof of the user's intent.
    """
    if target not in refs:
        return "위치를 다시 조회해 주세요."
    by_alias={}
    for row in refs.values():
        consumers={v["module"]+"::"+v["name"] for v in row["consumers"] if v["kind"]=="function"}
        by_alias.setdefault(row["alias"],set()).update(consumers)
    if len(by_alias)!=2:
        return "어느 사용처를 바꿀까요?"
    alias=refs[target]["alias"]
    other,=[k for k in by_alias if k!=alias]
    roles=[]
    for a,b in ((alias,other),(other,alias)):
        unique=by_alias[a]-by_alias[b]
        if len(unique)!=1:
            return "어느 사용처를 바꿀까요?"
        roles.append(next(iter(unique)))
    labels=[k.split("::")[-1] for k in roles]
    ask=f"‘{labels[0]}’, ‘{labels[1]}’ 중 어느 쪽을 바꿀까요?"
    # A fully qualified target must be a single complete name, not a prefix.
    # If one or more are mentioned, never fallback to a weaker role name.
    keys=sorted({r["alias"]+"::"+r["function"] for r in refs.values()})
    def marked(keys,index):
        matches,_=signals(request,dict(roles=keys,axes=["",""]),index)
        return [k for k,m in zip(keys,matches,strict=True) if any("::" in word for word in m)]
    if "::" in request:
        name=alias+"::"+refs[target]["function"]
        return None if marked(keys,{k:[] for k in keys})==[name] and request.lstrip().startswith(name) else ask
    # Only derive the distinguishing prefixes of a matched pair. The existing
    # Korean word boundary reader decides whether such a word is present.
    suffix=commonprefix([x[::-1] for x in labels])
    terms={k:[] for k in roles}
    if len(suffix)>=2:
        stems=[x[:-len(suffix)] for x in labels]
        if min(map(len,stems))>=2 and len(set(stems))==2:
            terms={k:[v] for k,v in zip(roles,stems,strict=True)}
    matches,_=signals(request,dict(roles=roles,axes=["",""]),terms)
    if matches[1] or not any(request.lstrip().startswith(word) for word in matches[0]):
        return ask
    return None


class Veto:
    """The host supplies the existing intent.signals function and approval policy."""
    def run(self,request,respond,rule):
        self.original_request=request
        return super().run(request,respond,rule)

    def review(self,action):
        if action["target"] in self.refs:
            reason=question(self.original_request,self.refs,action["target"],self.signals)
            if reason:
                return dict(status="ask",question=reason)
        return super().review(action)

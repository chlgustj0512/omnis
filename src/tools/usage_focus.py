"""A view of existing expression sites. May narrow an offer, never mint one."""
import json
from os.path import commonprefix
import re
from hashlib import sha256

KEEP=re.compile(r"그대로|유지|보존|변경\s*없이|(?:바꾸|건드리|손대|고치|수정하)지|건들지|제외|빼고|말고")
NEGATED=re.compile(r"(?:유지|보존|제외|그대로)[가-힣 ]{0,5}(?:말|않|아니)|취소|하지\s*마|말아\s*줘야")
CHANGE=re.compile(r"바[꾸꿔]|조정|변경|고[쳐치]|수정|내[리려]|올[리려]|인상|인하|적용|낮[춰추]|높[여이]|올려")
TAIL=r"(?:에만|에서만|이랑|랑|만|에서|에게|은|는|을|를|의|쪽은|쪽만|쪽을|쪽|에|이|가|와|과|으로|도|엔|에도|에선|만은)?"


def match(text,terms):
    # A collision between a longer name and a shorter name + suffix is ambiguous.
    hits={}
    for scope,words in terms.items():
        for word in words:
            pattern=r"(?<![\w:])"+re.escape(word)+TAIL+r"(?=$|[^\w:])"
            for m in re.finditer(pattern,text):
                hits.setdefault(m.span(),set()).add(scope)
    if any(len(keys)!=1 for keys in hits.values()):
        return []
    return sorted((a,b,next(iter(names))) for (a,b),names in hits.items())


def resolve(text,roles,full_names):
    if not text.strip() or NEGATED.search(text):
        return None
    labels=[name.split("::")[-1] for name in roles]
    if len(labels)!=2 or len(set(labels))!=2:
        return None
    terms={role:{label} for role,label in zip(roles,labels)}
    shared=commonprefix([n[::-1] for n in labels])
    # A role and the category may share an extra final syllable. Keep all
    # unambiguous cuts, e.g. 동부접수 and 서부접수 also share 부접수.
    for size in range(2,min(len(shared),min(map(len,labels))-2)+1):
        for role,n in zip(roles,labels):
            terms[role].add(n[:-size])
    if "::" in text:
        # Never fall back from a misspelled qualified name to a partial match.
        spans=match(text,{name:{name} for name in full_names})
        if len(spans)!=1 or text.count("::")!=1 or KEEP.search(text):
            return None
        a,b,name=spans[0]
        return (None,name,[(a,b,text[a:b])])
    spans=match(text,terms)
    if not spans:
        return None
    # Each mention needs its own evidence. An exclusion alone never selects
    # the other side. Mixed or contradictory directives require a question.
    wants,keeps=set(),set()
    for i,(a,b,role) in enumerate(spans):
        rest=text[b:spans[i+1][0] if i+1<len(spans) else len(text)]
        if KEEP.search(rest):
            if CHANGE.search(KEEP.sub("",rest)):
                return None
            keeps.add(role)
        elif CHANGE.search(rest) or text[a:b].endswith(("만","만은")):
            wants.add(role)
        else:
            return None
    if len(wants)!=1 or keeps & wants:
        return None
    return next(iter(wants)),None,[(a,b,text[a:b]) for a,b,_ in spans]


def role_map(refs):
    grouped={}
    for r in refs.values():
        keys={v["module"]+"::"+v["name"] for v in r["consumers"] if v["kind"]=="function"}
        grouped.setdefault(r["alias"],set()).update(keys)
    if len(grouped)!=2:
        return {}
    a,b=grouped
    left,right=grouped[a]-grouped[b],grouped[b]-grouped[a]
    if len(left)!=1 or len(right)!=1:
        return {}
    return {a:next(iter(left)),b:next(iter(right))}


class Focus:
    """Supply scope_image and scope_digest on the host. Keep the host review and approval path."""
    def run(self,request,respond,rule):
        self.request_text=request
        self.selected=()
        self.offer_session=None
        self.question_text="어느 사용처를 변경할까요?"
        return super().run(request,respond,rule)

    def list_rows(self):
        self.selected=()
        self.offer_session=None
        rows=super().list_rows()
        if not isinstance(rows,list):
            return rows
        roles=role_map(self.refs)
        names=sorted({v["alias"]+"::"+v["function"] for v in self.refs.values()})
        self.question_text=("어느 사용처를 변경할까요? "+", ".join(sorted(roles.values()))).strip()
        unresolved=dict(확인필요=self.question_text,도구="ask",목록=rows)
        binding=resolve(self.request_text,sorted(roles.values()),names)
        if not binding:
            return unresolved
        role,fullname,quotes=binding
        keys=list(self.refs)
        if fullname:
            aliases={r["alias"] for r in self.refs.values() if r["alias"]+"::"+r["function"]==fullname}
            if len(aliases)!=1:
                return unresolved
            role=roles[next(iter(aliases))]
        keep,=[r for r in roles.values() if r!=role]
        uses=[sorted({v["module"]+"::"+v["name"] for v in r["consumers"] if v["kind"]=="function"})
              for r in self.refs.values()]
        if sha256(self.scope_image.read_bytes()).hexdigest()!=self.scope_digest:
            raise ValueError("E_SCOPE_IMAGE")
        args=[]
        for data in (keys,uses,[role],[keep]):
            args.extend(["--arg",json.dumps(data,ensure_ascii=False,separators=(",",":"))])
        if sum(len(s.encode("utf-16-le")) for s in args)>44000:
            return unresolved
        filtered=self.native("run",self.scope_image,"사용범위::조회",*args)
        if (not isinstance(filtered,list) or not filtered or filtered[0]!="OK"
            or [k for k,us in zip(keys,uses) if role in us and keep not in us]!=filtered[1:]):
            return unresolved
        choices=[]
        for row in rows:
            key=row["target"]
            if key not in filtered[1:] or (fullname and row["함수"]!=fullname):
                continue
            graph,node=self.bound(key)
            if len(graph.public[node])!=1:
                continue
            choices.append(dict(row,at=1) if len(row["values"])==1 else row)
        if not choices:
            return unresolved
        self.selected=tuple(row["target"] for row in choices)
        self.offer_session=self.session
        return dict(요청근거=[q[2] for q in quotes],변경=role,보호=keep,편집후보=choices,
                    다른위치수=len(rows)-len(choices),안내="편집후보의 target과 정수 순번 at 한 개를 사용해.",
                    나머지표지=[x["target"] for x in rows if x["target"] not in self.selected])

    def review(self,action):
        if not self.refs:
            return super().review(action)
        if not self.selected:
            return dict(status="ask",question=self.question_text)
        if self.offer_session!=self.session:
            return dict(error="E_SNAPSHOT")
        if action["target"] not in self.selected:
            return dict(error="요청에 맞는 편집후보 중에서 선택해.",후보=list(self.selected))
        return super().review(action)

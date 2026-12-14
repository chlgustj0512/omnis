"""Experimental, read-only recovery for full public names separated by a space.

The existing reader gets the first decision. This fallback cannot invent a
short name. Only a complete observed Korean name with one word break can
be rejoined. Returned quotes always refer to the original request.
"""
import re
import unicodedata

class SpacedRoles:
    def __init__(self,reader):
        self.reader=reader

    def resolve(self,text,roles,full_names,aliases=None):
        prior=self.reader.resolve(text,roles,full_names,aliases)
        if prior or "::" in text or len(roles)!=2 or unicodedata.normalize("NFC",text)!=text:
            return prior
        labels=[s.split("::")[-1] for s in roles]
        if len(set(labels))!=2 or not all(re.fullmatch(r"[가-힣]{2,64}",x) for x in labels):
            return None
        hits=[]
        for role,label in zip(roles,labels):
            choices=[re.escape(label[:i])+r"[ \t]+"+re.escape(label[i:]) for i in range(1,len(label))]
            pattern=r"(?<![\w:])(?P<name>"+"|".join(choices)+")"+self.reader.PART+r"(?![\w:])"
            for m in re.finditer(pattern,text):
                hits.append((m.start(),m.end(),role))
        hits.sort()
        if not hits or any(a<end for (_,end,_),(a,_,_) in zip(hits,hits[1:])):
            return None
        # Keep negative instructions closed except for a separate terminal
        # sentence protecting the *other*, explicitly identified full name.
        end=len(text)
        keep=re.search(r"건드리지[ \t]+(?:마|말아[ \t]*줘|마세요)[.!]?\s*\Z",text)
        if keep:
            if len(hits)!=2 or hits[0][2]==hits[1][2]: return None
            a,b,_=hits[1]
            if not re.search(r"[.!][ \t]*\Z",text[:a]) or text[b:keep.start()].strip():
                return None
            if not text[a:b].endswith(("은","는")): return None
            end=keep.start()
        excluded={i for a,b,_ in hits for i in range(a,b) if text[i] in " \t"}
        offsets=[i for i in range(end) if i not in excluded]
        query="".join(text[i] for i in offsets)+("유지" if keep else "")
        answer=self.reader.resolve(query,roles,full_names,aliases)
        if not answer: return None
        target,qualified,quotes=answer
        if qualified or not target or len(quotes)!=len(hits):
            return None
        original=[]
        for (start,stop,_),(a,b,role) in zip(quotes,hits):
            if stop>len(offsets) or offsets[start]!=a or offsets[stop-1]+1!=b:
                return None
            original.append((a,b,text[a:b]))
        if keep and target!=hits[0][2]:
            return None
        return target,None,original

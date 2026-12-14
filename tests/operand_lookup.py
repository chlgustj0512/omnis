"""Read-only experiment. No access to editor commands or write handles."""
import json
from hashlib import sha256
from collections import defaultdict
def wire(v):return json.dumps(v,ensure_ascii=False,separators=(",",":"))
def key(raw):return sha256(raw.encode()).hexdigest()
def check(ok):
    if not ok:raise ValueError("invalid selection or changed snapshot")
def unique(pairs):
    check(len(pairs)==len(dict(pairs)))
    return dict(pairs)

class Lookup:
    def __init__(self,raw,stamp):
        check(key(raw)==stamp)
        self.raw,self.stamp=raw,stamp
        doc=json.loads(raw,object_pairs_hook=unique)
        check(doc["target"]==doc["selected"]["id"] and doc["format"]=="omnis-layout/1")
        check(doc["columns"]==["instruction","site","instructionLine","type","literalOrSymbol","inputs"])
        types=unique(doc["types"])
        check(all(type(k)is int and k>0 and type(t)is str for k,t in types.items()))
        check([s["site"]for s in doc["sites"]]==list(range(1,1+len(doc["sites"]))))
        last=0
        for pc,index,line,t,text,args in doc["rows"]:
            check(type(pc)is int and pc>last and type(index)is int and 0<index<=len(doc["sites"]))
            check(type(line)is int and line>0 and type(text)is str and type(args)is list and len(args)<=2)
            check(all(type(k)is int and k in types for k in [t,*args]))
            last=pc
    def panel(self,mode):
        check(self.stamp==key(self.raw))
        doc=json.loads(self.raw)
        rows=[[i,t,value,args]for i,site,line,t,value,args in doc["rows"]]
        if mode=="named":
            table=[dict(pc=i,type=t,value=v,inputs=a)for i,t,v,a in rows]
        elif mode=="rows":table=rows
        elif mode=="groups":
            groups=defaultdict(list)
            for i,t,v,a in rows:groups[(t,tuple(a))].append([i,v])
            table=[[t,list(args),items]for (t,args),items in groups.items()]
        else:raise ValueError("unknown mode")
        return dict(types=doc["types"],table=table)
    def resolve(self,stamp,reply):
        check(stamp==self.stamp==key(self.raw) and type(reply)is str and len(reply)<=256)
        answer=json.loads(reply,object_pairs_hook=unique)
        check(type(answer)is dict and set(answer)=={"pc"} and type(answer["pc"])is int)
        pc=answer["pc"]
        if pc==0:return dict(status="unresolved")
        doc=json.loads(self.raw)
        for i,index,line,t,value,args in doc["rows"]:
            if i==pc:
                return dict(status="selected",session=stamp,target=doc["target"],artifact=doc["artifactSha256"],
                    site=doc["sites"][index-1],pc=i,instructionLine=line,type=t,value=value,inputs=args,
                    types=[pair for pair in doc["types"]if pair[0]in [t,*args]])
        raise ValueError("missing instruction")

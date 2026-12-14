"""Exact controls prepared by a human/editor, not inferred from natural language.
The reference harness never executes the program being queried. It runs only the
separately built, pinned Omnis search tool on copied display rows.
"""
from test_requirements import ROOT,EXE,OUT,BEFORE,checked,get,save,Path,digest,json,sys,tempfile,read,PRIOR
from operand_lookup import wire,unique,key,Lookup,check
from wire_expected import GOLD
from trial_wire_query import CASES
from review_fold_file import sample
from review_restore import Counts
import re
SOURCE=OUT/"initial/정확한위치.omni"
# These are explicit UI choices. No expected location or true/false success is supplied.
CHOICES=[
 (1,"+",[1]),(1,"+",[1,1]),(2,"/",[1,1]),(7,"0b001",[]),(5,"unknown",[]),(1,"8",[]),
 (1,"1001",[]),(1,"777",[]),(1,"1017",[]),(1,"1000",[]),(1,"1058",[]),(1,"777",[]),
 (1,"-",[1]),(8,"0b01",[]),(3,"false",[]),(1,"15",[]),(1,"+",[1,1]),(1,"2",[]),
 (1,"1004",[]),(1,"1086",[]),(3,"true",[]),(1,"-",[1,1]),(1,"777",[]),(1,"2",[])]
def arguments(v,raw):
    check(type(raw)is str and len(raw)<=4096 and key(v.raw)==v.stamp)
    cmd=json.loads(raw,object_pairs_hook=unique)
    check(type(cmd)is list and len(cmd)==4)
    stamp,kind,value,inputs=cmd
    check(stamp==v.stamp and type(value)is str and type(inputs)is list and len(inputs)<=2)
    doc=json.loads(v.raw,object_pairs_hook=unique)
    # OBC1's five built-in types exist even when the function has no
    # instruction rows. An absent image-local compound ID is never guessed.
    types=set(range(1,6))|set(dict(doc["types"]))
    check(all(type(k)is int and k in types for k in (kind,*inputs)))
    def fields(t,x,ids):
        check(not any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in x))
        return f'result:{t},token:{wire(x)},inputs:{wire(ids)}'
    query="검색(stamp:"+wire(stamp)+","+fields(kind,value,inputs)+")"
    rows=[f"표시(pc:{pc},"+fields(t,x,a)+")" for pc,site,line,t,x,a in doc["rows"]]
    argv=["정확한위치","--arg",wire(stamp),"--arg","["+",".join(rows)+"]","--arg",query]
    check(len(rows)<=128 and len(wire(argv).encode())<=24000)
    return argv,(kind,value,inputs)
def execute(v,raw,helper,prepare=arguments):
    argv,condition=prepare(v,raw)
    code,reply,err,perf=sample([EXE,"run",helper,*argv])
    assert code==0 and not err,(err,raw)
    result=reply.decode().strip()
    d=json.loads(v.raw)
    matches=[pc for pc,s,l,t,x,a in d["rows"]if (t,x,a)==condition]
    if len(matches)==1:
        expected=matches[0]
        assert result=="성공("+str(expected)+")"
        info=v.resolve(v.stamp,wire(dict(pc=expected)))
        assert info["target"]==d["target"] and info["artifact"]==d["artifactSha256"]
    else:
        refusal="E_MULTIPLE"if matches else"E_MISSING"
        assert result=='실패("'+refusal+'")'
        info=dict(status="unresolved",reason=refusal)
    return info,perf,dict(request=["run",helper.name,*argv],response=result)
def report(doc):
    raw=wire(doc)
    return Lookup(raw,key(raw))
def negative(w,helper):
    d=get("operand-view")["views"]
    stars=report(d["stars"])
    changed=json.loads(stars.raw)
    changed["sourceTextSha256"]="0"*64
    changed2=json.loads(stars.raw)
    changed2["artifactSha256"]="0"*64
    examples=[[report(d["signal"]).stamp,1,"+",[1]],[report(changed).stamp,1,"+",[1]],
              [report(changed2).stamp,1,"+",[1]],[stars.stamp,True,"+",[1]],
              [stars.stamp,999,"+",[1]],[stars.stamp,1,5,[1]],[stars.stamp,1,"+",[1,1,1]],
              [stars.stamp,1,"+",[True]],[stars.stamp,1,"+\n",[1]],[stars.stamp,1,"+",1],
              [stars.stamp,1,"+",[1],"edit"]]
    for item in examples:
        try:arguments(stars,wire(item))
        except ValueError:continue
        else:raise AssertionError(item)
    # Invalid identity/order in raw calls also fails inside the Omnis component.
    def item(n):return '표시(pc:'+str(n)+',result:1,token:"7",inputs:[])'
    bad=[('"old"',[4],"1","[]","E_SNAPSHOT"),('"q"',[0],"1","[]","E_ROW"),
         ('"q"',[4,4],"1","[]","E_ROW"),('"q"',[4,8,5],"1","[]","E_ROW"),
         ('"q"',[4],"0","[]","E_QUERY"),('"q"',[4],"1","[0]","E_QUERY"),
         ('"q"',[4],"1","[1,2,3]","E_QUERY")]
    for stamp,pcs,out,ids,code in bad:
        q='검색(stamp:"q",result:'+out+',token:"7",inputs:'+ids+')'
        actual=checked(EXE,"run",helper,"정확한위치","--arg",stamp,"--arg",
                    "["+",".join(item(j)for j in pcs)+"]","--arg",q).stdout.decode().strip()
        assert actual=='실패("'+code+'")'
    extra=[]
    for name,t,x,inputs,reason in [("lights",7,"0b01",[],"E_MISSING"),("signal",3,"unknown",[],"E_MISSING"),
        ("signal",5,"or",[3,5],"E_MISSING"),("signal",5,"or",[5,3],8),
        ("stars",1,"+",[],"E_MISSING"),("stars",1,"+",[1,1],"E_MULTIPLE")]:
        v=report(d[name])
        a,_,_=execute(v,wire([v.stamp,t,x,inputs]),helper)
        assert a.get("pc",a.get("reason"))==reason
        extra.append(reason)
    return dict(invalid=len(examples),raw=len(bad),extra=extra)

def run(w):
    helper=w/"정확한위치.obc";ref=w/"prior.obc"
    checked(EXE,"build",SOURCE,helper);checked(BEFORE,"build",SOURCE,ref)
    assert digest(helper)==digest(ref)
    assert checked(EXE,"run",helper).stdout.decode().strip()=="성공(14)"
    docs=get("operand-view")["views"]
    assert docs==read(PRIOR/"operand-view.json")["views"]
    costs=Counts();results=[]
    for i,((name,_),choice,expected) in enumerate(zip(CASES,CHOICES,GOLD,strict=True)):
        v=report(docs[name]);cmd=wire([v.stamp,*choice])
        result,perf,local=execute(v,cmd,helper)
        assert result.get("pc",0)==expected
        assert (result.get("reason")=="E_MULTIPLE")==(i in (1,7,11,22))
        # Cost of internal process serialization counted apart from any model tokens.
        results.append(dict(name=name,index=i,query=list(choice),stamp=v.stamp,reply=result,
            request=costs(cmd),internalHandoff=costs(wire(local)),
            complete=costs(wire(dict(snapshot=docs[name],request=cmd,local=local,receipt=result))),**perf))
    return dict(source=digest(SOURCE),binary=digest(EXE),reader=digest(helper),modelCalls=0,
                negative=negative(w,helper),cases=results)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if not (OUT/"typed-lookup.json").exists():save("typed-lookup",r)
    print("PASS",len(r["cases"]),r["negative"])

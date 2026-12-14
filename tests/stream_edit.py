"""3-4-4-2. Source and replacement are independent of expected raw byte spans."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json,subprocess
import text16_vectors as vectors
from text16_vectors import ROOT,save,digest,quote,official

OUT=ROOT/"output/stream-0.23"
EXE=OUT/"omnis.exe"
IMAGE=OUT/"구간편집.obc"
LINES=OUT/"줄표시.obc"
SRC=ROOT/"src/stream"
def sha(raw):return sha256(raw).hexdigest()

def request(file,position,count,replacement):
    return [IMAGE,"문자::편집준비","문자::편집중","문자::편집완료","--read-file",file,
            "--arg",str(position),"--arg",str(count),"--arg",quote(replacement)]

def command(action,args,dest=None,ticket=None):
    suffix=[] if dest is None else ["--out",dest,"--expect",ticket]
    return [EXE,action+"-stream",*args[:6],*suffix,*args[6:]]

def call(action,args,dest=None,ticket=None,fail=None):
    cmd=command(action,args,dest,ticket)
    p=subprocess.run(cmd,capture_output=True,timeout=180)
    if fail:
        assert p.returncode in (2,3) and not p.stdout and fail in p.stderr.decode(),(action,fail,p.returncode,p.stderr[:420],p.stdout[:230])
        return
    assert not p.returncode and not p.stderr,(action,p.returncode,p.stderr[:420])
    answer=json.loads(p.stdout)
    assert answer["action"]==action
    assert sha(p.stdout.partition(b',"plan":')[2].rstrip()[:-1])==answer["ticket"]
    if ticket:assert answer["ticket"]==ticket
    return answer

def scenario(d,name,word,offsets,index,count,new,full=True):
    source=d/(name+".in")
    output=d/(name+".out")
    raw=word.encode()
    source.write_bytes(raw)
    args=request(source,index,count,new)
    left,right=offsets[index-1],offsets[index-1+count]
    expected=raw[:left]+new.encode()+raw[right:]
    preview=call("plan",args)
    assert not output.exists()
    plan=preview["plan"]
    assert plan["format"]=="omnis-stream/1"
    assert plan["inputBytes"]==len(raw) and plan["outputBytes"]==len(expected)
    assert plan["chunks"]==max(1,(len(raw)+511)//512)
    assert plan["imageSha256"]==digest(IMAGE)
    assert (plan["inputSha256"],plan["outputSha256"])==(sha(raw),sha(expected))
    info=json.loads(plan["summary"])
    assert info==dict(source=dict(bytes=len(raw),scalars=len(word),graphemes=len(offsets)-1),
                      startByte=left,endByte=right),(name,index,count,info,left,right)
    if full:
        for action in ("save","verify"):
            assert call(action,args,output,preview["ticket"])["plan"]==plan
            assert output.read_bytes()==expected
    assert source.read_bytes()==raw
    return dict(name=name,sourceBytes=len(raw),characters=len(offsets)-1,at=index,count=count,
                span=[left,right],resultBytes=len(expected),resultSha256=sha(expected),chunks=plan["chunks"])

def success_cases(d):
    props=vectors.properties()
    words=[("",1,0,"처음"),("",1,0,""),("한",1,1,""),("가나다",4,0,"끝"),
           ("가나다",2,2,"끝"),("봄👩🏽‍💻날",2,1,"꽃"),("한é한",2,0,"\u0308"),
           ("\ufeff맑음\r\n눈",4,1,"\n"),("🇯🇵🇰🇷🇨",2,1,""),("a"*512,513,0,"!"),
           ("a"*512,1,512,""),("a"*1024,513,0,"갓"),("가"*511+"꿈",512,1,"꿈"),
           ("가나",1,2,'"\\\r\n\t😃'),("abc",1,1,"한"*4096)]
    examples=[]
    for j,(word,i,k,new) in enumerate(words):
        examples.append(scenario(d,"example"+str(j),word,vectors.reference(word,props),i,k,new))
    examples.append(scenario(d,"combining","a"+"\u0301"*15102+"z",[0,30205,30206],1,1,"고"))
    examples.append(scenario(d,"flags","🇰"*1025,list(range(0,4097,8))+[4100],255,257,"표"))
    examples.append(scenario(d,"long","한"*100000,range(0,300001,3),50000,3,"봄👩🏽‍💻날"))
    print("complete writes",len(examples),flush=True)
    tests=[]
    for cluster in ("한","é","👩🏾‍🚀","👨‍👩‍👧‍👦","🇰🇷🇺🇸🇨","क्ष","क्\u200dष","\r\n","1️⃣","⛹️‍♀️"):
        for split in range(1,len(cluster.encode())):
            n=512-split
            word="a"*n+cluster+"z"
            tests.append((d,"split"+str(len(tests)),word,vectors.reference(word,props),n+1,1,"X"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        actual=list(pool.map(lambda arg:scenario(*arg),tests))
    assert len(actual)==107,len(actual)
    print("split writes",len(actual),flush=True)
    def test_one(row):
        n,(word,offsets)=row
        # Use the official test boundaries directly. Rotate through all positions,
        # insertion, replacement and deletion. No derived transition-table oracle.
        k=n%2
        i=n%(len(offsets)-k)+1
        return scenario(d,"official"+str(n),word,offsets,i,k,"" if n%3==1 else "★",False)
    with ThreadPoolExecutor(max_workers=3) as pool:
        plans=list(pool.map(test_one,enumerate(official())))
    assert len(plans)==1093
    print("official edits",len(plans),flush=True)
    return dict(examples=examples,byteSplits=len(actual),completeCopies=len(actual)+len(examples),
                officialPlans=len(plans),officialResults=sha(json.dumps(plans,sort_keys=True).encode()))


if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="구간 편집 ") as folder:
        result=success_cases(Path(folder))
        save(OUT/"edits.json",result)
        print("PASS",result["completeCopies"],result["officialPlans"])

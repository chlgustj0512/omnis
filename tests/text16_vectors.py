"""Independent vector reader, scalar-based reference and runtime probes for 3-4-4-1."""
from hashlib import sha256
from pathlib import Path
from random import Random
import json,sys,subprocess
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"src/stdlib/text16"
sys.path.insert(0,str(SRC))
import make_tables as ucd
OUT=ROOT/"output/text16-0.23"
PARENT=ROOT/"output/diagnostics-0.23"
EXE=PARENT/"omnis.exe"
LIB=SRC/"문자.ons"
IMAGE=OUT/"문자.obc"
def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def save(p,doc):
    raw=(json.dumps(doc,ensure_ascii=False,indent=2)+"\n").encode()
    if not p.exists() and "--record" in sys.argv:
        with p.open("xb") as f:f.write(raw)
    assert read(p)==doc,p
def cli(*args,exe=EXE,fail=None):
    p=subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60)
    if fail:
        assert p.returncode in (2,3) and fail in p.stderr.decode(),(fail,p.stderr[:500],p.stdout[:120])
        return p.stderr.decode()
    if p.returncode or p.stderr:raise RuntimeError(p.stderr.decode()[:700])
    return p.stdout.decode().strip()
def quote(v):
    if type(v)==int:return str(v)
    return '"'+''.join('\\u%04x'%ord(c) if ord(c)<32 else '\\'+c if c in ('"','\\') else c for c in v)+'"'

def batch(image,queries):
    # Leave space for a long workspace path and supplementary characters on Windows.
    args=[]; group=[];size=0
    def send():
        doc=json.loads(cli("run-many",image,*args))
        assert doc["imageSha256"]==digest(image)
        for row,(name,params) in zip(doc["results"],group,strict=True):
            assert (row["entry"],row["args"])==(name,params)
            yield row["value"]
    for name,*values in queries:
        params=[quote(x) for x in values]
        inc=["--case",name,*[a for s in params for a in ("--arg",s)]]
        n=len(subprocess.list2cmdline(inc).encode('utf-16le'))+2
        if group and (len(group)>=100 or size+n>49000):
            yield from send()
            args=[];group=[];size=0
        group.append((name,params));args.extend(inc);size+=n
    if group:yield from send()

def official():
    for line in ucd.raw("GraphemeBreakTest").splitlines():
        body=line.partition("#")[0].strip()
        if not body:continue
        word="";expected=[]
        for field in body.split():
            if field=="÷":expected.append(len(word.encode()))
            elif field!="×":word+=chr(int(field,16))
        yield word,expected

def properties():
    g={};i={};p=set()
    # Retain three independent dimensions. No compact table or transition machine.
    for points,(v,) in ucd.rows("GraphemeBreakProperty"):
        for cp in points:g[cp]=v
    for points,fields in ucd.rows("DerivedCoreProperties"):
        if fields[0]=="InCB":
            for cp in points:i[cp]=fields[1]
    for points,(v,) in ucd.rows("emoji-data"):
        if v=="Extended_Pictographic":p.update(points)
    return g,i,p

def reference(word,props):
    types,indic,pics=props
    chars=list(map(ord,word))
    g=[types.get(c,"Other") for c in chars]
    x=[indic.get(c) for c in chars]
    def cut(j):
        a,b=g[j-1],g[j]
        control=("CR","LF","Control")
        if (a,b)==("CR","LF"):return False
        if a in control or b in control:return True
        if a=="L" and b in ["L","V","LV","LVT"]:return False
        if a in ("V","LV") and b in ("V","T"):return False
        if a in ("LVT","T") and b=="T":return False
        if b in ("SpacingMark","Extend","ZWJ") or a=="Prepend":return False
        if x[j]=="Consonant":
            k=j-1
            while k>=0 and x[k] in ("Linker","Extend"):k-=1
            if k>=0 and x[k]=="Consonant" and "Linker" in x[k+1:j]:return False
        if chars[j] in pics and a=="ZWJ":
            k=j-2
            while k>=0 and g[k]=="Extend":k-=1
            if k>=0 and chars[k] in pics:return False
        if a==b=="Regional_Indicator":
            k=j-1
            while k>=0 and g[k]=="Regional_Indicator":k-=1
            return (j-k-1)%2==0
        return True
    return [len(word[:j].encode()) for j in range(len(word)+1) if j==0 or j==len(word) or cut(j)]

def extras(props):
    rng=Random(1600344)
    alphabet=list('가각A\r\n\u0001\t\\"각éé\u0308💻🏿\ufe0f👋👩\u200d🇰🇷🇺🇸क्ष\u0600\u093e\u200c\u0378')+['\U0010ffff','\U000e0067','\U000e007f','\U0001fae9']
    words=["","한","한","단어", "e\u0301","🇰🇷🇺🇸🇨","👩🏽\u200d💻","\r\n\n",'"\\\b\f\t',
           "क्\u200dष", "\u0600\n", "👨‍👩‍👧‍👦"*4,"a"+"\u0301"*300,"🇰"*129]
    for _ in range(320):
        word=""
        for _ in range(rng.randrange(1,39)):
            if rng.randrange(4):word+=rng.choice(alphabet)
            else:
                c=rng.randrange(1,0x110000)
                if not 0xd800<=c<=0xdfff:word+=chr(c)
        words.append(word)
    for w in words:yield w,reference(w,props)

def verify(image,rows,names):
    tests=[]
    for w,offsets in rows:
        for op in names:tests.append(("문자::"+op,w))
    answers=batch(image,tests)
    for word,offsets in rows:
        raw=word.encode()
        for op in names:
            reply=next(answers)
            if op in ("경계","offsets"):
                assert json.loads(reply)==offsets,(repr(word),offsets,reply)
            elif op in ("길이","length"):assert int(reply)==len(offsets)-1
            elif op in ("부호수","scalars"):assert int(reply)==len(word)
            else:
                assert op in ("나누기","split") and reply.startswith("성공(") and reply.endswith(")")
                chunks=json.loads(reply[3:-1],strict=False)
                assert [s.encode() for s in chunks]==[raw[a:b] for a,b in zip(offsets,offsets[1:])]
                assert ''.join(chunks).encode()==raw
    assert next(answers,None) is None
    return len(tests)
def check():
    official_tests=list(official())
    assert len(official_tests)==1093
    props=properties()
    for w,v in official_tests:assert reference(w,props)==v
    extra=list(extras(props))
    data,stats=ucd.make()
    assert data==ucd.TABLE.read_bytes()
    normal=verify(IMAGE,official_tests,["경계","길이","부호수","나누기"])
    more=verify(IMAGE,extra,["offsets","length","scalars","split"])
    return dict(version="16.0.0",annex=29,revision=45,inputs=ucd.SHA,table=stats,
        official=len(official_tests),officialChecks=normal,extra=len(extra),extraChecks=more,
        independentReference=True,splitByteRoundtrip=True,modelCalls=0,executable=digest(EXE),image=digest(IMAGE))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    save(OUT/"vectors.json",result)
    print(result["official"],result["officialChecks"],result["extraChecks"])

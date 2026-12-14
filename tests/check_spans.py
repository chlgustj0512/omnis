"""Differential search, quote boundaries, checked source coordinates and stale approvals."""
from trial_spans import *
MODULE=ROOT/"src/bootstrap/원문구간.omni"
OBC=ROOT/"build/spans/spans.obc"
SHA=digest(OBC)
def command(*args,fail=None):
    r=subprocess.run([EXE,"spans",*map(str,args)],capture_output=True,timeout=35)
    if fail:
        assert r.returncode and not r.stdout and fail in r.stderr.decode(),(fail,r.stderr[:240])
        return
    assert not r.returncode,r.stderr.decode()
    result=json.loads(r.stdout)
    assert result["engine"]==SHA and result["format"]=="omnis-spans/1"
    return result
def point(text):
    row=text.split("\n")[-1]
    return dict(line=text.count("\n")+1,column=len(row)+1,utf16=len(row.encode("utf-16-le"))//2)
def diff(text,q,k=4,w=5,source=None,bom=0):
    raw=text.encode();query=q.encode()
    pos=[i for i in range(len(raw)) if raw.startswith(query,i)]
    options=["--text",text] if source is None else [source]
    version=anchor.digest(text) if source is None else digest(source)
    cursor=[]
    count=0
    while True:
        doc=command(*options,"--find",q,"--context",w,"--limit",k,*cursor)
        assert doc["fileSha256"]==version and doc["coordinates"]==("text" if source is None else "file")
        for hit,a in zip(doc["results"],pos[count:count+k],strict=True):
            b=a+len(query);left=raw[:a].decode();right=raw[b:].decode()
            l=left[-w:] if w else "";r=right[:w]
            assert hit==dict(byteRange=[a+bom,b+bom],text=q,left=l,right=r,
                contextRange=[a+bom-len(l.encode()),b+bom+len(r.encode())],start=point(left),end=point(left+q)),hit
        count+=len(doc["results"])
        if count==len(pos):
            assert doc["next"]==dict(state="none")
            return count
        assert doc["results"] and doc["next"]==dict(state="more",byte=pos[count]+bom)
        cursor=["--from",pos[count]+bom,"--expect-sha256",version]

def tests(w):
    for stage,exe in enumerate((EXE,ROOT/"output/batch-0.23/omnis.exe")):
        target=w/f"{stage}.obc"
        call("build",MODULE,target,exe=exe)
        assert digest(target)==SHA
    def run(name,*args):
        return call("run",OBC,"구간::"+name,*[x for a in args for x in ("--arg",wire(a))],exe=EXE)
    assert run("자르기","가🦊a",3,7)=='성공("🦊")'
    assert run("자르기","가🦊a",1,4)=='실패("E_BOUNDARY")'
    assert run("자르기","가",-1,0)=='실패("E_RANGE")'
    assert run("찾기","aaaa","aa",0,2).endswith("[0, 1], next: 있음(2)))")
    assert run("찾기","글","",0,1)=='실패("E_RANGE")'
    cases=[("가가가가","가가",1,0),("aaaaa","aaa",2,64),("a🧩다\r\nb🧩","🧩",3,1),
           ("𐀀ab𐀀ab","𐀀ab",1,1),("e\u0301é"+"가가","가",4,3),("e\u0301é","é",2,2),
           ("가\r\n🧩 가","가",2,1),("","a",1,0),('a"\\b\tb','\\',1,1),
           ("가" * 681+"abc문장123"+"나"*680+"문장123","문장123",1,2),
           ("a"*2047+"🧩ab" * 2+"x"*4100+"🧩ab","🧩ab",2,1),
           ("X"*8800,"X"*1023+"c",1,0),("a"*4097+"b","a"*1023+"b",3,2),
           ("ab"*220+"zz","ab",128,1),("가a"*511+"a"*24+"b","aaaa",5,6)]
    rng=random.Random(66106)
    for i in range(48):
        s="".join(rng.choices("한a한abc🥣🧩\t\r\n\u0301",k=rng.randint(6,124)))
        start=rng.randrange(len(s))
        cases.append((s,s[start:start+rng.randint(1,8)],rng.randint(3,16),rng.randrange(16)))
    n=sum(diff(*test) for test in cases)
    src=w/"원문.txt";text="x\r\n카페́ ☕\n🙂 끝"
    src.write_bytes(b"\xef\xbb\xbf"+text.encode())
    n+=diff(text,"끝",2,64,src,3)
    original=digest(src)
    src.write_bytes(text.encode())
    command(src,"--find","끝","--from",0,"--expect-sha256",original,fail="E_REVISION")
    for bad in (b"bad\0text",b"\xff"):
        src.write_bytes(bad)
        command(src,"--find","word",fail="E_UTF8")
    q="원 3원 3원";h=anchor.digest(q)
    proof=["--text",q,"--expect-sha256",h]
    ok=["--quote",4,8,"3원"]
    two=command(*proof,*ok,"--quote",9,13,"3원")
    assert [r["byteRange"] for r in two["results"]]==[[4,8],[9,13]]
    negatives=[("E_RANGE",[*ok,*ok]),("E_QUOTE",[*ok,"--quote",9,13,"4원"]),
               ("E_BOUNDARY",["--quote",0,2,"원"]),("E_RANGE",["--quote",0,20,"원"]),
               ("E_ARGUMENT",["--find",""]),("E_ARGUMENT",["--find","원","--limit",0]),
               ("E_ARGUMENT",["--find","원","--context",65]),("E_ARGUMENT",["--find","원",*ok]),
               ("E_BOUNDARY",["--find","원","--from",2]),("E_ARGUMENT",["--find","원","--limit",1,"--limit",2])]
    for code,argv in negatives:command(*proof,*argv,fail=code)
    command("--text",q,*ok,fail="E_REVISION")
    command("--text",q,"--find","3","--from",0,fail="E_REVISION")
    pkg=before.BASE/"0/unit1.ons"
    located=json.loads(call("locate",pkg,"1-4",exe=EXE))
    info,=located["statements"]
    found=command(pkg,"--within",info["id"],"--find","201","--context",64)
    assert found==command(pkg,"--within","1-4","--find","201","--context",64)
    assert found["decodedSha256"]==located["decodedSha256"] and found["revision"]==located["revision"]
    assert found["scope"]["id"]==info["id"] and found["coordinates"]=="decoded-omni"
    assert len(found["results"])==6
    lo,hi=info["byteRange"]
    for result in found["results"]:
        a,b=result["byteRange"];c,d=result["contextRange"]
        assert lo<=c<=a<b<=d<=hi and info["text"].encode()[a-lo:b-lo]==b"201"
    command(pkg,"--within","1-3","--expect-sha256",digest(pkg),"--quote",a,b,"201",fail="E_RANGE")
    command(pkg,"--within","8-8-8","--find","201",fail="E_ID")
    src.write_bytes(b"\xef\xbb\xbf"+MODULE.read_bytes().replace(b"\n",b"\r\n"))
    line=command(src,"--within","9-5","--find","출력","--context",64)
    hit,=line["results"];a,b=hit["byteRange"]
    assert src.read_bytes()[a:b]=="출력".encode() and hit["start"]==point(src.read_bytes()[3:a].decode())
    assert hit["contextRange"]==line["scope"]["byteRange"]
    return dict(binary=digest(EXE),kernel=SHA,differential=len(cases)+1,matches=n,errors=len(negatives)+7,
                scoped=found["results"],raw=two,direct=5)
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=tests(Path(d))
    if "--record" in sys.argv:driver.sealed(OUT/"checks.json",r)
    assert r==read(OUT/"checks.json")
    print("PASS",r["differential"],r["matches"],r["errors"])

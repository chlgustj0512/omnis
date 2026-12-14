"""Boundary, Unicode and error equivalence for the complete-row adapter."""
from test_wire_rules import (EXE,STREAM,BEFORE,ROOT,Path,checked,save,tempfile,sys,digest,
                             json,base,view)
import random,re
def sources():
    for n in (10,15,31,124,127,128,253,254,255,256,508,509,510,511,512,513,514,515,1023,1024,1025,4097):
        row='반환 "'+"a"*(n-len('반환 ""'.encode()))+'"'
        assert len(row.encode())==n
        yield str(n),"글자",row,2+int(n<512)
    for n in (490,501,502,503,504,505,506,507,508,509,510,511,512,513,1012,1013):
        yield "utf"+str(n),"글자",'반환 "'+"a"*n+'가😀한\\n\\"b"',None
    for i,(ty,x)in enumerate([("정수","(1 + 2) * 3"),("분수","(3 - 1)/7"),("logic","논리.모름"),
                              ("글자",'"한글English😀"'),("글자",r'"a\\b\"c"'),("판정","1<=2 and 2>=1"),
                              ("list<integer>","[1,2,3]"),("정수","9"*300),("글자",'"a"\n')]):
        yield "typed"+str(i),ty,"return "+x,None
    for i,x in enumerate(['"','"\\','"\\u11','"\\uDEAD"','"\\9"','"X"4','\x00','\x60x','\x601\x60','0b1_',
                        '1 ,,','1..2',']','<',':','1<=','7-','1/ ','1한글','(4','2\t 2','1+거짓','a+',
                        '0x1','1%','(3%2','1.=2','+','.','\\n','1<>2']):
        yield "outside"+str(i),"정수","반환 "+x,None
    rng=random.Random(147)
    for i in range(40):
        x="".join(rng.choice('0123 ()[],.+-/^@*%!=\x60b\\"<:_>한가') for _ in range(rng.randrange(1,30)))
        yield "random"+str(i),"integer","반환 "+x,None

def run(w):
    answers={};valid=0
    for tag,kind,row,fast in sources():
        src=w/"줄.omni"
        src.write_bytes(f"1 함수 main\n1-1 output {kind}\n1-2 {row}\n".encode())
        results=[];stats=[]
        for i,tool in enumerate((BEFORE,STREAM,EXE)):
            dest=w/f"{tag}-{i}.obc"
            p=base.execute(tool,"build",src,dest,"--stats")
            if p.returncode:
                assert p.returncode==2 and p.stderr and not p.stdout and not dest.exists(),(tag,p)
                results.append(("error",p.stderr));continue
            assert not p.stderr
            results.append(("ok",dest.read_bytes()))
            stats.append(json.loads(p.stdout))
        assert results[0]==results[1]==results[2],(tag,row,str(results)[:320])
        if stats:
            valid+=1
            assert stats[1]["directRows"]==0
            assert {k:v for k,v in stats[2].items()if k!="directRows"}=={k:v for k,v in stats[1].items()if k!="directRows"}
            if fast is not None:assert stats[2]["directRows"]==fast,tag
            answers[tag]=dict(source=digest(src),artifact=digest(dest),direct=stats[2]["directRows"])
        else:
            assert fast is None and not tag.startswith(("utf","typed")),(tag,p.stderr)
            message=p.stderr.decode().split("줄.omni")[-1].strip()
            assert re.search(r"\bE_[A-Z0-9_]+\b",message),(tag,message)
            answers[tag]=dict(source=digest(src),diagnostic=message)
    src=view.SAMPLE
    external=json.loads(checked(EXE,"build",src,w/"explicit.obc","--generator",EXE.parent/"generator.obc","--stats").stdout)
    builtin=json.loads(checked(EXE,"build",src,w/"local.obc","--stats").stdout)
    assert not external["directRows"]and builtin["directRows"] and digest(w/"explicit.obc")==digest(w/"local.obc")
    assert valid>=47 and len(answers)-valid>=50
    return dict(binary=digest(EXE),stream=digest(STREAM),before=digest(BEFORE),cases=answers,
                 valid=valid,errors=len(answers)-valid,external=external["directRows"],builtin=builtin["directRows"])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    print("PASS",r["valid"],r["errors"])
    save("rows",r)

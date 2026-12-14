"""Source-driven differential checks for bit contracts and named field discovery."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from unicodedata import normalize

from test_source_inference import EXE, ROOT, ROW, RECORDS, check_positive, inspect_via, match, native
from source_fixture import pin
from source_bindings import SourceIndex, facts, inspect
from source_inference import ENGINE
from function_fields import find_reads, package_reads
from binding_table import field_usage


def as_index(expr,width,value):
    return f"integer.widen(unsigned<{width}>.reinterpret({expr}))-({value})+1"


def wrapped(expr,width,value,checked):
    if not checked:
        return match(f"[R(score:3)][{as_index(expr,width,value)}]"),ROW
    inner=match(f"[R(score:3)][{as_index('payload',width,value)}]",records="")
    nested="\n".join(line.replace("1-2","1-2-1-1",1) for line in inner.splitlines()[2:])
    return (f"1 function main\n1-1 output integer\n1-2 match {expr}\n1-2-1 case ok(payload)\n"
            +nested+"\n1-2-2 case err(e)\n1-2-2-1 return -7\n"+RECORDS),"1-2-1-1-1-1"


def scope_checks(exe,work):
    files=[ROOT/"examples/circuits"/name for name in ("조작패드.omni","패드점수.omni")]
    pinned=[]
    for i,src in enumerate(files):
        p=work/src.name
        p.write_bytes(pin(src.read_text(encoding="utf8"),"pad-score",i,i==0).encode())
        pinned.append(p)
    reply,code=find_reads(pinned,"읽기","점수","경기",details=True)
    assert code==0 and reply["status"]=="unique" and len(reply["sites"])==1
    target,=reply["matches"]
    assert target["reads"]==1 and (target["declaration"]["source"],target["declaration"]["path"])==(1,"1-1")
    assert find_reads(list(reversed(pinned)),"읽기","점수","경기",reply["review"])[0]["status"]=="stale"
    assert find_reads(pinned,normalize("NFD","읽기"),normalize("NFD","점수"),"경기",reply["review"])[1]==0
    pkg,candidate,image=work/"old.ons",work/"candidate.ons",work/"new.obc"
    native([exe,"pack",pkg,*pinned])
    old=json.loads(pkg.read_bytes())
    orig=sha256(pkg.read_bytes()).hexdigest()
    uid=target["declaration"]["id"]
    impact=json.loads(native([exe,"impact",pkg,uid]))
    assert impact["revision"]==old["revision"] and impact["selected"]["id"]==uid
    native([exe,"patch",pkg,old["revision"],candidate,uid,"name","득점"])
    new=json.loads(candidate.read_bytes())
    a,b=({n["id"]:n for n in v["nodes"]} for v in (old,new))
    assert a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==[uid]
    assert b[uid]["attributes"]["name"]=="득점" and sha256(pkg.read_bytes()).hexdigest()==orig
    routed=work/"by-name.ons"
    for mod,stamp,state in ((None,old["revision"],"ambiguous-function"),("경기",new["revision"],"stale")):
        response,code=package_reads(pkg,"읽기","점수",mod,stamp,rename="득점",destination=routed)
        assert code==1 and response["status"]==state and not routed.exists()
    response,code=package_reads(pkg,"읽기","점수","경기",old["revision"],rename="득점",destination=routed)
    assert code==0 and response["candidateRevision"]==new["revision"] and routed.read_bytes()==candidate.read_bytes()
    retry,code=package_reads(pkg,"읽기","점수","경기",old["revision"],rename="득점",destination=routed)
    assert code==0 and retry==response
    try:
        package_reads(pkg,"읽기","점수","경기",rename="다른이름",destination=routed)
    except ValueError as exc:
        assert "E_CONFLICT" in str(exc)
    else:
        raise AssertionError("overwrote a candidate")
    assert routed.read_bytes()==candidate.read_bytes() and sha256(pkg.read_bytes()).hexdigest()==orig
    native([exe,"build",candidate,image])
    cases=[(["주함수"],"성공(있음(9))"),(["연습::읽기"],"17")]
    for bits,start,want in (("00000000",0,"성공(있음(5))"),("00000011",0,"성공(없음)"),
                            ("01000000",6,"성공(있음(7))"),("10100110",7,'실패("E_RANGE")')):
        cases.append((["경기::읽기","--arg","0b"+bits,"--arg",str(start)],want))
    for args,expected in cases:
        assert [native([exe,"run",p,*args]).decode().strip() for p in (pkg,candidate,image)]==[expected]*3
    extra=work/"checks.omni"
    extra.write_text(("1 function read module:M\n1-1 input a type:R\n1-2 input b type:S\n1-3 output integer\n"
                      "1-4 return record.copy(a,score:b.score).score+a.score\n"+
                      RECORDS.replace("record R","record R module:M").replace("record S","record S module:M")+
                      "4 function read module:N\n4-1 output integer\n4-2 return 0\n"),
                     encoding="utf8")
    args=([extra],"read","score")
    assert find_reads(*args)[0]["status"]=="ambiguous-function"
    both,code=find_reads(*args,"M",details=True)
    assert code==1 and both["status"]=="ambiguous-field" and sorted(m["reads"] for m in both["matches"])==[1,2]
    assert find_reads(*args,"N")[0]["status"]=="no-read"
    assert find_reads([extra],"missing","score")[0]["status"]=="missing-function"
    for via in (False,True):
        local,code=inspect([extra],"1-4",expression_reader=via)
        assert code==0 and sum(r.get("access")=="replacement" for r in local["bindings"])==1
        view=field_usage(local,1)
        assert view["fieldReads"]==3 and view["count"]["known"]==1
    old_rows=[r for r in facts([extra]) if r[0] not in ("field-access-version","field-update")]
    old_index=SourceIndex(old_rows,[extra])
    stmt=old_index.path[0,"1-4"].number
    assert [u.begin for u in old_index.uses[stmt] if old_index.is_replacement(u)]==[
        next(r["range"][0] for r in local["bindings"] if r.get("access")=="replacement")]
    extra.write_text(match("[][1]"),encoding="utf8")
    assert find_reads([extra],"main","score")[0]["status"]=="incomplete"
    return {"selection":target,"allIds":len(a),"outputs":[[args,want] for args,want in cases],
            "namedCandidate":response["candidateRevision"],"originalRevision":old["revision"],
            "impactStatements":len(impact["directUses"]),"ambiguousReadCounts":[1,2],
            "states":["unique","stale","ambiguous-function","ambiguous-field","no-read","missing-function","incomplete"]}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("exe",nargs="?",default=EXE,type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--widths",action="store_true")
    a=p.parse_args()
    exe=a.exe.resolve()
    high=2**64-1
    valid=[
        ("0b0000_0001",8,1,False),("비트열(bits).반전(bit_not)(0b0001)",4,14,False),
        ("bits<4>.bit_and(0b1100,0b1010)",4,8,False),("비트열.논리합(0b0100,0b0010)",4,6,False),
        ("bits.bit_xor(0b1010,0b0110)",4,12,False),("bits.concat(0b00,0b01)",4,1,False),
        ("bits<4>.concat(0b1,0b001)",4,9,False),
        ("bits.concat(bits.concat(0b0,0b00),0b1)",4,1,False),
        ("bits<4>.reinterpret(signed<4>.of(-1))",4,15,False),
        ("bits<8>.reinterpret(unsigned<8>.of(127))",8,127,False),
        ("bits<64>.reinterpret(signed<64>.of(-1))",64,high,False),
        ("bits.concat(0b1,0b"+"0"*63+")",64,1<<63,False),
        ("bits.shift_left(0b1011,1)",4,6,True),("bits<4>.shift_right(0b1011,signed<4>.of(3))",4,1,True),
        ("bits.shift_left(0b1,0)",1,1,True),("bits<2>.slice(0b10100110,0)",2,2,True),
        ("bits<2>.slice(0b10100110,6)",2,2,True),("bits<2>.slice(0b10100110,7)",2,None,True),
        ("비트열.왼쪽이동(0b11,-1)",2,None,True),("bits.shift_right(0b00,unsigned<64>.of(18446744073709551615))",2,None,True),
    ]
    invalid=[
        ("bits.bit_not(true)",1,False,"E_TYPE"),("bits<4>.bit_not(0b01)",4,False,"E_TYPE"),
        ("bits.bit_xor(0b01,0b1)",2,False,"E_TYPE"),("bits<8>.bit_or(0b1000,0b0001)",8,False,"E_TYPE"),
        ("bits.concat(0b1,1)",2,False,"E_TYPE"),("bits<2>.concat(0b01,0b1)",2,False,"E_TYPE"),
        ("bits.concat(0b1,0b"+"1"*64+")",1,False,"E_WIDTH"),("bits<4>.reinterpret(0b1111)",4,False,"E_TYPE"),
        ("bits<4>.reinterpret(1)",4,False,"E_TYPE"),("bits.reinterpret(unsigned<4>.of(1))",4,False,"E_WIDTH"),
        ("bits<3>.reinterpret(signed<4>.of(-1))",3,False,"E_TYPE"),("0b1",8,False,"E_TYPE"),
        ("signed<4>.reinterpret(signed<4>.of(-1))",4,False,"E_TYPE"),
        ("bits<1>.slice(1,0)",1,True,"E_TYPE"),("bits.slice(0b010,0)",1,True,"E_WIDTH"),
        ("bits<3>.slice(0b11,0)",3,True,"E_TYPE"),("bits.shift_right(0b01,0b1)",2,True,"E_TYPE"),
        ("bits<4>.shift_left(0b01,1)",4,True,"E_TYPE"),("bits.shift_left(0b11,1)",2,False,"E_TYPE"),
    ]
    report={"runtime":sha256(exe.read_bytes()).hexdigest(),"engine":sha256(ENGINE.read_bytes()).hexdigest(),
            "valid":{},"invalid":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:
        work=Path(td)
        file=work/"query.omni"
        for expr,width,value,checked in valid:
            src,row=wrapped(expr,width,value or 0,checked)
            file.write_text(src,encoding="utf8")
            try:
                report["valid"][expr]=check_positive(exe,[file],row,-7 if value is None else 3)
            except Exception as exc:
                raise AssertionError(expr) from exc
        for expr,width,checked,error in invalid:
            src,row=wrapped(expr,width,1,checked)
            file.write_text(src,encoding="utf8")
            _,fields,_,resolved=inspect_via(exe,[file],row)
            u,=fields
            assert resolved[u.key]=={"state":"E_TYPE","node":0},(expr,resolved[u.key])
            proc=subprocess.run([exe,"check",file],capture_output=True)
            assert proc.returncode==2 and f" {error}:".encode() in proc.stderr,(expr,proc.stderr)
            report["invalid"][expr]={"field":"E_TYPE","compile":error}
        if a.widths:
            report["widths"]=[]
            for w in range(1,65):
                # All ones carries the signed -1 bit pattern and the largest unsigned value.
                value=(1<<w)-1
                expr=f"bits<{w}>.reinterpret(signed<{w}>.of(-1))"
                src,row=wrapped(expr,w,value,False)
                file.write_text(src,encoding="utf8")
                valid_width=check_positive(exe,[file],row,3)
                wrong=w+1 if w<64 else 63
                src,row=wrapped(expr,wrong,value,False)
                file.write_text(src,encoding="utf8")
                _,fields,_,answers=inspect_via(exe,[file],row)
                assert answers[fields[0].key]=={"state":"E_TYPE","node":0}
                proc=subprocess.run([exe,"check",file],capture_output=True)
                assert proc.returncode==2 and b"E_TYPE" in proc.stderr
                report["widths"].append({"width":w,"unsignedValue":str(value),"valid":valid_width,"rejectedWidth":wrong})
        report["scope"]=scope_checks(exe,work)
        if a.out:
            a.out.parent.mkdir(parents=True,exist_ok=True)
            a.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
            if exe==EXE:
                (a.out.parent/"패드선수득점.ons").write_bytes((work/"candidate.ons").read_bytes())
                (a.out.parent/"패드원본.ons").write_bytes((work/"old.ons").read_bytes())
    print("PASS",len(valid),"valid,",len(invalid),"invalid, named lookup and checked rename")


if __name__=="__main__":
    main()

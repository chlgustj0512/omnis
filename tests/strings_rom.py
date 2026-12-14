"""Board UTF-8 constants. Independent layout, execution, old image and negative controls."""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import json,struct,sys
from build_rom import BIN,BASE,ROOT,PARENT,DEST,digest,execute
from sums_rom import machine,raw_image,unpack,program,run_case,driver,read,many,wire

EXAMPLE=ROOT/"src/rom/글자예제.omni"
TEXT="A가🪐"
SAMPLES=[(EXAMPLE,k,v) for k,v in [("전체길이","8"),("첫바이트","있음(65)"),("한글시작","있음(234)"),
                                   ("마지막","있음(144)"),("끝너머","없음"),("앞너머","없음")]]
CAP=982864
START=0x1100b0


def rules():
    items=[(0,[0,1,7,8,9,65536]),(8,[8]*128),(0,[CAP-8]),(CAP-8,[0]),(CAP,[])]
    rows=[]
    for start,lengths in items:
        offsets=[]
        for n in lengths:
            offsets.append(START+start)
            start+=8+((n+7)&~7)
        rows.append(("글자위치",[start if not lengths else offsets[0]-START,lengths],"성공("+str(offsets+[start])+")"))
    for s,l,problem in [(-8,[],"START"),(1,[],"START"),(0,[0]*129,"START"),(0,[-1],"SIZE"),
                        (0,[CAP+1],"SIZE"),(0,[CAP-7],"LIMIT"),(CAP,[0],"LIMIT")]:
        rows.append(("글자위치",[s,l],f'실패("E_RV_TEXT_{problem}")'))
    replies=many(DEST/"relocation.obc",[("주소::"+name,list(map(wire,v))) for name,v,_ in rows],exe=BIN)
    for response,(_,_,want) in zip(replies,rows,strict=True):
        assert response["value"]==want,(response,want)
    return dict(cases=len(rows),sha256=sha256(wire(rows).encode()).hexdigest())


def boundary(p):
    # Separate the machine storage limit from the front end's compiler budget.
    # This valid standalone program reads the length in the first slot.
    rows=[]
    for length in (0,1,3912,3913,16384,CAP-8):
        padded=(length+7)&~7
        size=padded+8
        words=[0x11000513,0x00c51513,0x0b053503,0x00000593,0x00100073]
        code=20+4*len(words)
        first=[(n<<20)|19 for n in (0x4f4,code,0,size%2048,size//2048)]
        raw=struct.pack("<10I",*first,*words)+struct.pack("<Q",length)+b"x"*length+b"\0"*(padded-length)
        file=p/f"vector{length}.bin"
        file.write_bytes(raw)
        assert str(length)==execute(BIN,"run-rv64",file)==machine(raw)["result"]
        rows.append(dict(length=length,bytes=size,sha256=digest(file)))
    return rows


def inspect(src,entry,out,text):
    file=out/"out.elf"
    blob=file.read_bytes()
    detail=json.loads(execute(BIN,"inspect-rv64",file))
    data=json.loads(execute(BIN,"map-rv64",src,entry))
    trace=json.loads(execute(BIN,"profile-rv64",file,src,entry))
    code,pool=unpack(raw_image(blob))
    assert detail["format"]=="omnis-elf/2" and detail["flags"]==5 and detail["text"]["flags"]==4
    assert trace["textSha256"]==data["text"]["sha256"]==detail["text"]["sha256"]==sha256(pool).hexdigest()
    assert detail["offset"]==((176+len(pool)+4095)&~4095)
    assert detail["fileBytes"]==data["bytes"]==len(code)
    assert data["text"]["bytes"]==detail["text"]["bytes"]==len(pool)
    assert data["text"]["unique"]==detail["text"]["entries"]==1
    assert detail["text"]["virtual"]==START and data["text"]["capacity"]==CAP
    assert data["text"]["items"][0]["length"]==len(text.encode())
    assert pool==struct.pack("<Q",len(text.encode()))+text.encode()+b"\0"*((-len(text.encode()))%8)
    assert trace["sha256"]==data["sha256"]==sha256(code).hexdigest()
    return {k:data["text"][k] for k in ("references","unique","unsharedBytes","bytes","sha256")}


def reject(p,example):
    original=example.read_bytes()
    data=raw_image(original)
    bad=[]
    def modify(b,i,n):return b[:i]+bytes([n])+b[i+1:]
    def check(name,b,ext=".elf",error="E_RV_FILE"):
        f=p/(name+ext)
        f.write_bytes(b)
        execute(BIN,"run-rv64",f,fail=error)
        if ext==".elf":
            execute(BIN,"inspect-rv64",f,fail=error)
        bad.append(dict(name=name,error=error,sha=digest(f)))
    for i in (16,24,56,68,72,80,96,104,112,120,124,128,136,144,152,160,168,176,183,192,4096,4100,4104,4108,4112):
        check("header"+str(i),modify(original,i,original[i]^1))
    check("zero",modify(original,184,0))
    check("utf8",modify(original,184,255))
    check("trim",original[:-4])
    check("extend",original+b"\0"*4)
    check("badPadding",modify(modify(original,176,1),185,1))
    check("rawTrim",data[:-4],".bin")
    check("rawUTF8",modify(data,len(data)-1,0xff),".bin")
    check("rawLengths",modify(data,7,data[7]^1),".bin")
    for ext,body,at in ((".elf",original,184),(".bin",data,len(data)-8)):
        f=p/("different"+ext)
        f.write_bytes(modify(body,at,ord("B")))
        assert execute(BIN,"run-rv64",f)=="있음(66)"
        for op in ("verify-rv64","profile-rv64"):
            execute(BIN,op,f,EXAMPLE,"첫바이트",fail="E_RV_MISMATCH")
        bad.append(dict(name=f.name,error="E_RV_MISMATCH",sha=digest(f)))
    # Refuse a store into the text, an instruction fetch in it, a length
    # read at the payload address and a return of a non-start address.
    for name,ins in [("write",[0x0a053823]),("jump",[0x0b050067]),("middle",[0x0b853503]),
                     ("interior",[0x0b850513,0x00d00593])]:
        code=4*(8+len(ins))
        words=[(n<<20)|19 for n in (0x4f4,code,0,16,0)]+[0x11000513,0x00c51513,*ins,0x00100073]
        check(name,struct.pack("<"+"I"*len(words),*words)+data[-16:],".bin","E_RV_BOARD")
    return bad


def compare(p):
    rows=[]
    for key,text in [("empty",""),("one","a"),("mixed",TEXT),("ko","가"*256),("max","a"*1016),
                     ("over","a"*1017),("new","가"*600),("page","A"*3912),("next","A"*3913),("long","가"*8192)]:
        folder=p/key
        folder.mkdir()
        src=folder/"s.omni"
        src.write_bytes(program(json.dumps(text,ensure_ascii=False),"text").encode())
        row=dict(key=key,source=digest(src),length=len(text.encode()))
        for label,tool in (("before",PARENT),("after",BIN)):
            image=folder/(label+".elf")
            if label=="before" and row["length"]>1016:
                execute(tool,"build",src,image,"--rv64",fail="E_RV_TEXT_LIMIT")
                assert not image.exists()
                row[label]=dict(error="E_RV_TEXT_LIMIT")
                continue
            execute(tool,"build",src,image,"--rv64")
            data=raw_image(image.read_bytes())
            stats=json.loads(execute(tool,"run-rv64",image,"--stats"))
            assert stats.pop("value")==text==machine(data)["result"]
            assert execute(BIN,"run-rv64",image)==text
            code,table=unpack(data)
            row[label]=dict(file=image.stat().st_size,code=len(code),table=len(table),raw=len(data),
                            image=digest(image),**stats)
        rows.append(row)
    return rows


def run():
    sample=[]
    probes=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as path:
        home=Path(path)
        checks=rules()
        limits=boundary(home)
        for src,entry,expected in SAMPLES:
            p=home/entry
            p.mkdir()
            item=run_case(p,src,entry,expected)
            item["table"]=inspect(src,entry,p,TEXT)
            if entry in ("끝너머","마지막"):
                assert item["table"]["references"]==2
            sample.append(item)
        print("PASS sample",flush=True)
        bad=reject(home,home/"첫바이트"/"out.elf")
        print("PASS refusals",len(bad),flush=True)
        comparison=compare(home)
        for text in (TEXT,"","e\u0301","한글","🙂", "a"*4096):
            raw=text.encode()
            positions={-2**63,-1,0,len(raw)-1,len(raw),2**63-1}
            if len(raw)<16:
                positions.update(range(len(raw)))
            for pos in sorted(positions):
                p=home/str(len(probes))
                p.mkdir()
                src=p/"probe.omni"
                expr=f'text.byte_at({json.dumps(text,ensure_ascii=False)},{pos})'
                src.write_bytes(program(expr,"option<integer>").encode())
                want=f"있음({raw[pos]})" if 0<=pos<len(raw) else "없음"
                row=run_case(p,src,"main",want)
                probes.append(dict(pos=pos,n=len(raw),**row))
        p=home/"many"
        p.mkdir()
        src=p/"many.omni"
        lines=["1 function main","1-1 output integer"]
        for i in range(133):
            lines.append(f'1-{i+2} const a{i} value:"item{i}"')
        lines.append("1-135 return text.byte_length(a132)")
        src.write_bytes(("\n".join(lines)+"\n").encode())
        cross=run_case(p,src,"main","7")
        detail=json.loads(execute(BIN,"map-rv64",src,"main"))["text"]
        assert detail["unique"]==133 and detail["items"][-1]["address"]==START+132*16
        cross.update(unique=detail["unique"],bytes=detail["bytes"])
    return dict(binary=digest(BIN),reference=digest(PARENT),sample=sample,checks=checks,limits=limits,probes=probes,
                invalid=bad,compare=comparison,cross=cross)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    result=run()
    file=BASE/"strings.json"
    if "--record" in sys.argv:
        driver.sealed(file,result)
    assert result==read(file)
    print("PASS",len(result["probes"]),len(result["compare"]),len(result["invalid"]))

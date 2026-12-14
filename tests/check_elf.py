"""Construct the expected file independently, including reserved bytes and all 64-bit fields."""
from pathlib import Path
import json,struct,sys,tempfile
from unittest.mock import patch
import check_branches as last
from build_elf import ROOT,BASE,DEST,BIN,PARENT,previous,execute,digest
from check_branches import driver,read,SAMPLE,MODES,many,wire


def inherit(fn):
    with patch.multiple(last,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return fn()


def compare():
    return inherit(last.compare)


def detail():
    return inherit(last.detail)


def legacy():
    return inherit(last.legacy)


def oracle(length):
    ident=b"\x7fELF\x02\x01\x01"
    main=struct.pack("<16sHHIQQQIHHHHHH",ident,2,243,1,65536,64,0,0,64,56,1,0,0,0)
    seg=struct.pack("<IIQQQQQQ",1,5,4096,65536,65536,length,length,4096)
    return main+seg


def check_rules():
    good=[4,8,124,128,252,256,260,4092,4096,65532,65536,65540,131072,524288,1048572,1048576]
    errs=[(x,[65536,4096],"SIZE") for x in [-4,0,1,2,3,5,1048575,1048580,10**70]]
    errs.extend((4,v,"BOARD") for v in [[],[65536],[65536,4096,0],[4096,65536],[65536,2048],[0,4096]])
    queries=[("주소::실행머리",[str(n),"[65536,4096]"]) for n in good]
    queries.extend(("주소::실행머리",[str(n),wire(vals)]) for n,vals,_ in errs)
    expected=["성공("+str(list(oracle(n)))+")" for n in good]+['실패("E_RV_'+e+'")' for _,_,e in errs]
    observed=[]
    for i in range(0,len(queries),5):
        observed.extend(o["value"] for o in many(DEST/"relocation.obc",queries[i:i+5],exe=BIN))
    assert observed==expected,next((j,x[:70],y[:70]) for j,(x,y) in enumerate(zip(observed,expected)) if x!=y)
    return dict(lengths=good,refused=len(errs))


def images():
    rules=check_rules()
    modes=[]
    broken=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        w=Path(temp)
        for i,flags in enumerate(MODES):
            image=w/f"{i}.elf"
            flat=w/f"{i}.bin"
            parent=w/f"기준{i}.elf"
            for tool,path in [(BIN,image),(BIN,flat),(PARENT,parent)]:
                execute(tool,"build",SAMPLE,path,"--rv64",*flags)
            raw=image.read_bytes()
            size=len(raw)-4096
            assert raw==parent.read_bytes()==oracle(size)+bytes(3976)+flat.read_bytes()
            inspected=json.loads(execute(BIN,"inspect-rv64",image))
            assert inspected==dict(format="omnis-elf/1",machine=243,entry=65536,flags=5,offset=4096,
                                  virtual=65536,physical=65536,fileBytes=size,memoryBytes=size,alignment=4096,padding=3976)
            assert execute(BIN,"verify-rv64",image,SAMPLE,*flags)=="140"
            assert execute(PARENT,"run-rv64",image)==execute(BIN,"run-rv64",parent)==execute(BIN,"run-rv64",flat)=="140"
            modes.append(dict(flags=flags,sha=digest(image),flat=digest(flat),header=inspected))
        def refuse(label,b):
            p=w/f"bad{label}.elf"
            p.write_bytes(b)
            for cmd in ["inspect-rv64","run-rv64"]:
                execute(BIN,cmd,p,fail="E_RV_FILE")
            broken.append(label)
        for off in [0,4,5,6,7,15,16,18,20,24,31,32,40,48,52,54,56,58,60,63,64,68,72,80,88,96,103,104,111,112,119,120,4095]:
            damaged=bytearray(raw)
            damaged[off]^=2
            refuse(off,damaged)
        refuse("short",raw[:119])
        refuse("empty",oracle(0)+bytes(3976))
        refuse("shift",oracle(5)+bytes(3976)+raw[4096:4101])
        refuse("truncated",raw[:-4])
        altered=w/"본문.elf"
        altered.write_bytes(raw[:4096]+bytes(4)+raw[4100:])
        assert json.loads(execute(BIN,"inspect-rv64",altered))==inspected
        assert altered.read_bytes()!=raw
        execute(BIN,"verify-rv64",altered,SAMPLE,*flags,fail="E_RV_MISMATCH")
    return dict(binary=digest(BIN),previous=digest(PARENT),rules=rules,modes=modes,bad=broken)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--legacy" in sys.argv:
        data=legacy()
    else:
        data=dict(images=images(),graphs=compare(),branches=detail())
    for name,report in data.items():
        path=BASE/(name+".json")
        if "--record" in sys.argv:
            driver.sealed(path,report)
        assert report==read(path)
        print("PASS",name,digest(path))

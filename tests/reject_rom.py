"""Negative controls for the result contract and invalid exit values in the local test VM."""
from tempfile import TemporaryDirectory
from pathlib import Path
import struct,sys
from check_frames import driver,read
from build_rom import ROOT,BASE,BIN,PARENT,digest,execute
from build_verified import BIN as PRE_STATES
from sums_rom import SENSOR

LOST="""1 function main
1-1 output result<option<integer>,text>
1-2 return 전달(last:ok(some(-77)),first:err("중단"))
2 function 전달
2-1 input first type:result<option<integer>,text>
2-2 input last type:result<option<integer>,text>
2-3 output result<option<integer>,text>
2-4 const x value:propagate(first)
2-5 return last
"""
OVERWRITE="""1 function main
1-1 output result<option<integer>,text>
1-2 var a type:result<option<integer>,text> value:err("원래")
1-3 set target:a value:ok(none)
1-4 return a
"""


def check():
    def small(rd,n):
        assert 0<=n<2048
        return (n<<20)|(rd<<7)|19
    # Stand-alone test vectors for the three result registers. No file IO
    # or host calls are available in the test board.
    cases={"wrongSide":(0,256,1),"unconsumed":(0,256,2),"nonemptyNone":(3,526,1),
           "emptyWithDataType":(0,512,1),"dataWithEmptyType":(0,270,0),
           "badKind":(0,1792,0),"truth":(3,258,0),"boolean":(2,257,0),
           "wideBits":(2,320,0),"badTextOffset":(3,13,0),"badNestedText":(7,269,0)}
    rows=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as f:
        w=Path(f)
        for key,code in (("lost",LOST),("overwrite",OVERWRITE)):
            src=w/(key+".omni")
            src.write_text(code,"utf8",newline="\n")
            image=w/(key+".elf")
            for tool in (BIN,PARENT):
                execute(tool,"run",src,fail="E_UNHANDLED")
                execute(tool,"build",src,image,"--rv64",fail="E_UNHANDLED")
                assert not image.exists()
        for name,(payload,tag,flag) in cases.items():
            path=w/(name+".bin")
            path.write_bytes(struct.pack("<4I",small(10,payload),small(11,tag),small(12,flag),0x100073))
            execute(BIN,"run-rv64",path,fail="E_RV_BOARD")
            rows.append(dict(case=name,file=digest(path)))
        # New results require a new reader. Old readers must never produce a plain zero.
        for name in ("영점","빈칸","대기중","끊김","영점안내"):
            p=w/(name+".bin")
            execute(BIN,"build",SENSOR,p,"--rv64",name)
            execute(PRE_STATES,"run-rv64",p,fail="E_RV_BOARD")
            execute(BIN,"verify-rv64",p,SENSOR,"빈칸" if name=="영점" else "영점",fail="E_RV_MISMATCH")
    return dict(binary=digest(BIN),unhandled=2,oldReader=5,mismatch=5,invalid=rows)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=check()
    path=BASE/"state-refusal.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert read(path)==data
    print("PASS",data["unhandled"],len(data["invalid"]),data["oldReader"])

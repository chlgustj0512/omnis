"""Compare every controller byte and offset in software and generated hardware."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from test_clock import iv
from test_source_inference import EXE, ROOT, native


DRIVER="""1 function completeTable
1-1 output list<integer>
1-2 var table type:list<integer> value:[]
1-3 var byte type:integer value:0
1-4 loop mode:times count:256
1-4-1 var pos type:integer value:0
1-4-2 loop mode:times count:8
1-4-2-1 const response value:경기::읽기(신호:bits<8>.reinterpret(unsigned<8>.wrap(byte)),시작:unsigned<3>.wrap(pos))
1-4-2-2 match response
1-4-2-2-1 case ok(some(score))
1-4-2-2-1-1 set target:table value:list.append(table,score)
1-4-2-2-2 case ok(none)
1-4-2-2-2-1 set target:table value:list.append(table,0)
1-4-2-2-3 case err(message)
1-4-2-2-3-1 if (message="E_RANGE")
1-4-2-2-3-1-1 then
1-4-2-2-3-1-1-1 set target:table value:list.append(table,-1)
1-4-2-2-3-1-2 else
1-4-2-2-3-1-2-1 set target:table value:list.append(table,-99)
1-4-2-3 set target:pos value:pos+1
1-4-3 set target:byte value:byte+1
1-5 return table
"""
TB="""module tb;
reg [7:0] data; reg [2:0] offset; wire [1:0] selected; wire failed;
omnis dut(data,offset,failed,selected);
integer d,k;
initial begin
    for (d=0;d<256;d=d+1)
        for(k=0;k<8;k=k+1) begin
            data=d; offset=k; #1;
            $display("%d %d %b %b",d,k,failed,selected);
        end
end
endmodule
"""


def main():
    out=ROOT/"output/bit-inference-0.23"
    out.mkdir(exist_ok=True)
    pad=ROOT/"examples/circuits/조작패드.omni"
    game=ROOT/"examples/circuits/패드점수.omni"
    expected=[-1 if k==7 else (5,7,9,0)[(d>>k)&3] for d in range(256) for k in range(8)]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        driver,pkg,image,hdl=(work/name for name in ("test.omni","test.ons","test.obc","pad.v"))
        driver.write_bytes(DRIVER.encode())
        native([EXE,"pack",pkg,pad,game,driver])
        native([EXE,"build",pkg,image])
        for cmd,artifact in (("run",pkg),("run-ir",pkg),("run",image)):
            assert json.loads(native([EXE,cmd,artifact,"completeTable"]))==expected
        native([EXE,"build-circuit",pad,"패드::선택신호",hdl])
        assert native([EXE,"verify-circuit",pad,"패드::선택신호",hdl]).strip()==b"OK"
        net=json.loads(native([EXE,"netlist",pad,"패드::선택신호"]))
        assert net["sha256"]==sha256(hdl.read_bytes()).hexdigest()
        (work/"tb.v").write_text(TB,encoding="ascii")
        iv(work,"iverilog",["-B","-g2005","-s","tb","-o","pad.vvp","pad.v","tb.v"])
        sim=iv(work,"vvp",["-M","pad.vvp"])
        observed=[]
        for line in sim.splitlines():
            byte,start,failed,signal=line.split()
            d,k=int(byte),int(start)
            assert (d,k)==divmod(len(observed),8)
            assert (failed,signal)==(("1","00") if k==7 else ("0",f"{(d>>k)&3:02b}"))
            observed.append(-1 if failed=="1" else (5,7,9,0)[int(signal,2)])
        assert observed==expected
        (out/"선택신호.v").write_bytes(hdl.read_bytes())
        report={"entry":"패드::선택신호","hdlSha256":net["sha256"],"gates":net["gates"],"depth":net["depth"],
                "cases":len(expected),"outcomes":{str(k):expected.count(k) for k in set(expected)},
                "software":["run/ons","run-ir/ons","run/obc"],"iverilog":iv(work,"iverilog",["-V"]).splitlines()[0],
                "reference":"k=7: E_RANGE and 00; k<7: (d >> k) & 3, selector 3 means empty roster slot",
                "hdlTableSha256":sha256(sim.encode()).hexdigest()}
        (out/"pad-check.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print(report)


if __name__=="__main__":
    main()

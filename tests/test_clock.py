"""Compare before/after traces with a behavioral oracle and Icarus Verilog.
The generated circuit is compiled as Verilog-2005. Data settle before the
clock edge; the time labels in the Omnis file are logical sample positions."""
from pathlib import Path
import hashlib, itertools, json, os, random, subprocess, sys, tempfile
from test_circuits import yosys

ROOT=Path(__file__).resolve().parents[1]
EXE=Path(sys.argv[1] if len(sys.argv)>1 else ROOT/"build/omnis.exe").resolve()
IVER=ROOT/".tools/iverilog/ucrt64"
EX=ROOT/"examples/circuits"
def sha(data): return hashlib.sha256(data).hexdigest()
def cli(*args,error=None):
    p=subprocess.run([EXE,*args],capture_output=True,encoding="utf8",timeout=20,env=dict(os.environ,PATH=""))
    if error:
        assert p.returncode>0 and error in p.stderr and not p.stdout,(p,error)
    else: assert p.returncode==0,p
    return p.stdout.strip()
def iv(tmp,cmd,args):
    relative=os.path.relpath(tmp,ROOT)
    lib=os.path.relpath(IVER/"lib/ivl",ROOT)
    args=[a[:2]+lib if a.startswith(("-B","-M")) else
          os.path.join(relative,a) if a.endswith((".v",".vvp")) else a for a in args]
    env=dict(os.environ,PATH=str(IVER/"bin")+os.pathsep+os.environ["PATH"],TMP=relative,TEMP=relative,TMPDIR=relative)
    p=subprocess.run([IVER/"bin"/(cmd+".exe"),*args],env=env,cwd=ROOT,
        stdin=subprocess.DEVNULL,capture_output=True,timeout=40)
    assert p.returncode==0 and b"error:" not in p.stderr.lower(),(str(tmp),cmd,args,p.returncode,p.stderr[-1500:])
    return p.stdout.decode("utf8",errors="replace").strip()
def profile(path,step,rising,reset,initial="init"):
    path.write_text("omnis-clock 1\nstep "+step+"\nedge "+("rising" if rising else "falling")+
                    "\nreset "+reset+(" "+initial if reset!="none" else ""),encoding="utf8")
def trace(tmp,source,cfg,events,expected,ref,kind,rows,check_negative=False):
    folder=tmp/str(len(rows));folder.mkdir()
    wave=folder/"samples.wave"; dest=folder/"circuit.v"
    # Input order must not change the semantic time and delta order.
    mixed=list(events); random.Random(581).shuffle(mixed)
    wire=lambda e:" ".join(map(str,[*e[:3],*([e[3]] if ref["reset"]!="none" else []),*("0b"+d for d in e[4:])]))
    wave.write_text("\n".join(wire(e) for e in mixed),encoding="ascii")
    data=list(map(json.loads,cli("sim-clock",source,cfg,wave).splitlines()))
    mapping=json.loads(cli("map-clock",source,cfg))
    widths=[r["width"] for r in mapping["registers"]]
    ports=[r["width"] for r in mapping["inputs"]]
    assert widths==ref["widths"] and ports==ref["ports"]
    assert mapping["edge"]==("rising" if ref["rise"] else "falling") and mapping["reset"]==ref["reset"]
    expected_before=["x"*w for w in widths]
    clk=rst=0
    for e,row,want in zip(events,data,expected,strict=True):
        time,delta,c,r,*inputs=e
        after=[s[2:].lower() for s in row["after"]]
        assert row["time"]==time and row["delta"]==delta and after==want,(kind,e,row,want)
        assert [s[2:].lower() for s in row["before"]]==expected_before
        edge=c!=clk and c==int(ref["rise"])
        async_reset=r and not rst and ref["reset"]=="async"
        assert row["edge"]==edge and row["reset"]==bool((edge or async_reset) and r)
        clk,rst=c,r;expected_before=want
    cli("build-clock",source,cfg,dest)
    assert cli("verify-clock",source,cfg,dest)=="OK"
    assert sha(dest.read_bytes())==mapping["sha256"]
    decl=["module tb; reg clk=0; reg rst=0;"]
    for i,w in enumerate(ports):decl.append(f"reg [{w-1}:0] in{i};")
    for i,w in enumerate(widths):decl.append(f"wire [{w-1}:0] q{i};")
    names=["clk"]+(["rst"] if ref["reset"]!="none" else [])
    names += [f"in{i}" for i in range(len(ports))]+[f"q{i}" for i in range(len(widths))]
    decl.append("omnis u("+",".join(names)+"); initial begin")
    def show(label):
        return '$display("'+label+' '+' '.join(["%b"]*len(widths))+'",'+",".join(f"q{i}" for i in range(len(widths)))+");"
    for e in events:
        decl.append("#1; "+show("B"))
        decl.extend(f"in{i}={len(s)}'b{s};" for i,s in enumerate(e[4:]))
        decl.append(f"#1; rst={e[3]}; #1; clk={e[2]}; #1; "+show("A"))
    decl.append("end endmodule")
    (folder/"tb.v").write_text("\n".join(decl),encoding="ascii")
    lib=os.path.relpath(IVER/"lib/ivl",folder)
    iv(folder,"iverilog",["-B"+lib,"-g2005","-s","tb","-o","sim.vvp","circuit.v","tb.v"])
    output=iv(folder,"vvp",["-M"+lib,"sim.vvp"])
    observed=[line.lower().split()[1:] for line in output.splitlines() if line.startswith(("A ","B "))]
    target=[[v[2:].lower() for v in d[k]] for d in data for k in ("before","after")]
    assert observed==target,(kind,list(zip(observed,target))[:8])
    # Check synthesis accepts the file and produces the requested reset kind.
    syn=yosys(folder,"-Q","-p","read_verilog circuit.v; proc; opt_clean; check -assert; write_json design.json")
    assert syn.returncode==0,syn.stderr[-500:]
    cells=json.loads((folder/"design.json").read_bytes())["modules"]["omnis"]["cells"]
    regs=[cell for cell in cells.values() if cell["type"] in ("$dff","$adff")]
    assert regs and all(c["type"]==("$adff" if ref["reset"]=="async" else "$dff") for c in regs)
    assert all(int(c["parameters"]["CLK_POLARITY"],2)==int(ref["rise"]) for c in regs)
    if check_negative:
        # Both states at step 1 are unconstrained. Assume equality at that
        # sample only, and prove equality one active edge later for any en/rst.
        model="""module reference(input clk,rst, input [0:0] in0, output reg [3:0] q0,q1);
always @(posedge clk) begin
 if(rst) begin q0<=0; q1<=0; end
 else if(in0) begin q0<=q0+1'b1; q1<=q0; end
end
endmodule
module compare(input clk,rst,en, output same);
wire [3:0] a,b,x,y;
omnis dut(clk,rst,en,a,b); reference spec(clk,rst,en,x,y);
assign same=(a==x)&&(b==y);
endmodule"""
        (folder/"reference.v").write_text(model)
        command="read_verilog circuit.v reference.v; prep -top compare -flatten; sat -seq 2 -set-at 1 same 1 -prove-skip 1 -prove same 1 -verify"
        proof=yosys(folder,"-Q","-p",command)
        assert proof.returncode==0 and "no model found: SUCCESS" in proof.stdout,(proof.stderr,proof.stdout[-800:])
        raw=dest.read_text()
        # Drop the historical value by wiring it to the wrong register.
        original=next(line for line in raw.splitlines() if "q1 <= {" in line)
        corrupt=raw.replace(original,"    q1 <= q1;")
        assert corrupt!=raw
        (folder/"wrong.v").write_text(corrupt)
        cli("verify-clock",source,cfg,folder/"wrong.v",error="E_CLOCK_VERIFY")
        iv(folder,"iverilog",["-B"+lib,"-g2005","-s","tb","-o","wrong.vvp","wrong.v","tb.v"])
        assert iv(folder,"vvp",["-M"+lib,"wrong.vvp"])!=output
        wrong=yosys(folder,"-Q","-p",command.replace("circuit.v","wrong.v"))
        assert wrong.returncode!=0 and "proof did fail" in wrong.stderr,wrong.stderr[-500:]
    rows.append(dict(name=kind,trace_sha256=sha(json.dumps(data,sort_keys=True).encode()),samples=len(data),
                     hdl_sha256=mapping["sha256"],register_widths=widths,dff=sum(int(c["parameters"]["WIDTH"],2) for c in regs),
                     synthesis=sorted({c["type"] for c in regs}),negative=check_negative,transition_proof=check_negative))
    return dest

def main(tmp):
    cfg=tmp/"target.clock"; src=tmp/"source.omni"; rows=[]
    score=EX/"점수기록.omni"
    for rise,reset in itertools.product((True,False),("sync","async","none")):
        profile(cfg,"다음",rise,reset,"처음")
        events=[(0,0,0,0,"0")]
        rng=random.Random(42)
        for j in range(1,100):
            c=(j//2)%2
            r=int(reset!="none" and (j in (1,2,6,11) or 57<=j<=58))
            events.append((j//3,j%3,c,r,str(int(rng.randrange(8)!=0))))
        state=prev=None
        expected=[];old_c=old_r=0
        for time,delta,c,r,en in events:
            edge=c!=old_c and c==int(rise)
            if r and (edge or (reset=="async" and not old_r)):state=prev=0
            elif edge and en=="1" and state is not None:prev,state=state,(state+1)%16
            expected.append([f"{v:04b}" if v is not None else "xxxx" for v in [state,prev]])
            old_c,old_r=c,r
        design=trace(tmp,score,cfg,events,expected,dict(widths=[4,4],ports=[1],rise=rise,reset=reset),
                     "점수기록-"+str(rise)+"-"+reset,rows,rise and reset=="sync")
        if rise and reset=="sync":
            package=tmp/"score.ons";cli("pack",package,score)
            assert cli("verify-clock",package,EX/"점수기록.clock",design)=="OK"
            mapping=json.loads(cli("map-clock",package,cfg))
            assert all("id" in r for r in mapping["registers"]+mapping["inputs"])
            for lang,mode in itertools.product(("ko","en","both"),("--compact","--explicit")):
                out=tmp/(lang+mode+".omni");cli("unpack",package,out,"--lang",lang,mode)
                assert cli("verify-clock",out,cfg,design)=="OK"
    src.write_text("""1 record Pair
1-1 field a type:bits<1>
1-2 field b type:bits<1>
2 function init
2-1 output Pair
2-2 return Pair(a:0b0,b:0b1)
3 function step
3-1 input old type:Pair
3-2 output Pair
3-3 return Pair(b:old.a,a:old.b)""",encoding="utf8")
    profile(cfg,"step",True,"async")
    events=[(i,0,i%2,int(i==1)) for i in range(12)]
    want=[["x","x"]]+[[str((i-1)//2%2),str(1-(i-1)//2%2)] for i in range(1,12)]
    trace(tmp,src,cfg,events,want,dict(widths=[1,1],ports=[],rise=True,reset="async"),"swap",rows)

    src.write_text("""1 record Chip
1-1 field raw type:bits<1>
1-2 field masked type:bits<1>
1-3 field same type:bits<1>
1-4 field both type:bits<1>
1-5 field either type:bits<1>
1-6 field diff type:bits<1>
1-7 field chosen type:bits<1>
2 function step
2-1 input old type:Chip
2-2 input a type:bits<1>
2-3 input b type:bits<1>
2-4 input sel type:boolean
2-5 output Chip
2-6 const common value:Chip(raw:a,masked:bits.bit_and(a,0b1),same:bits.bit_xor(a,a),both:bits.bit_and(a,b),either:bits.bit_or(a,b),diff:bits.bit_xor(a,b),chosen:a)
2-7 if sel
2-7-1 then
2-7-1-1 return common
2-7-2 else
2-7-2-1 return record.copy(common,chosen:b)""",encoding="utf8")
    events=[(0,0,0,0,"0","0","0")];values=[["x"]*7]
    for idx,(a,b,s) in enumerate(itertools.product("01xz",repeat=3),1):
        events.append((idx,0,0,0,a,b,s));values.append(values[-1])
        events.append((idx,1,1,0,a,b,s))
        ab=int(a) if a in "01" else None
        both="0" if "0" in (a,b) else "1" if (a,b)==("1","1") else "x"
        either="1" if "1" in (a,b) else "0" if (a,b)==("0","0") else "x"
        diff=str(int(a)^int(b)) if a in "01" and b in "01" else "x"
        chosen=a if s=="1" or a==b else b if s=="0" else "x"
        values.append([a,"x" if ab is None else a,"x" if ab is None else "0",both,either,diff,chosen])
    profile(cfg,"step",True,"none")
    trace(tmp,src,cfg,events,values,dict(widths=[1]*7,ports=[1]*3,rise=True,reset="none"),"four-state",rows)
    # Diagnostics must neither emit a partial trace nor create a bad design.
    wave=tmp/"bad.wave"
    for line,error in [
        ("0 0 0 0b0 0b0 0b0\n0 0 1 0b1 0b1 0b0","E_CLOCK_TIME"),
        ("1 0 0 0b0 0b0 0b0","E_CLOCK_TIME"),
        ("0 0 X 0b0 0b0 0b0","E_CLOCK_CONTROL"),
        ("0 0 0 0b_0 0b0 0b0","E_CLOCK_INPUT"),
        ("0 0 0 0b00 0b0 0b0","E_CLOCK_INPUT"),
        ("0 0 0 0b0 0b0 0b0\n2147483648 0 0 0b1 0b1 0b1","E_CLOCK_TIME")]:
        wave.write_text(line);cli("sim-clock",src,cfg,wave,error=error)
    for text,error in [("omnis-clock 2","E_CLOCK_FORMAT"),
                       ("omnis-clock 1\nstep step\nedge rising\nedge falling\nreset none","E_CLOCK_FORMAT"),
                       ("omnis-clock 1\nstep 처음\nedge rising\nreset none","E_CLOCK_TYPE"),
                       ("omnis-clock 1\nstep 다음\nedge rising\nreset sync 다음","E_CLOCK_TYPE")]:
        cfg.write_text(text,encoding="utf8");cli("build-clock",score,cfg,tmp/"missing.v",error=error)
        assert not (tmp/"missing.v").exists()
    return dict(passed=True,executable_sha256=sha(EXE.read_bytes()),cases=rows,projections=6,
                four_state_input_combinations=64,events=sum(r["samples"] for r in rows),
                oracle=iv(tmp,"iverilog",["-V"]).splitlines()[0])

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp: report=main(Path(tmp))
    EXE.with_name(EXE.stem+"-clock.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print(report["oracle"],len(report["cases"]),report["events"],"samples")

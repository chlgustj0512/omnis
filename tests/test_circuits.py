"""Verify the generated file, independently of Omnis' net simulator.
The SAT miter compares each total binary function with a behavioral spec.
Yosys and Python are test-only dependencies."""
import hashlib, itertools, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
EXE=Path(sys.argv[1] if len(sys.argv)>1 else ROOT/"build/omnis.exe").resolve()
def sha(data): return hashlib.sha256(data).hexdigest()

def cli(*args,err=None):
    p=subprocess.run([EXE,*args],capture_output=True,text=True,encoding="utf8",
                     timeout=20,env=dict(os.environ,PATH=""))
    if err is not None:
        assert p.returncode>0 and err in p.stderr, (err,p)
    else: assert p.returncode==0,p
    return p.stdout.strip()

def yosys(tmp,*args):
    modules=ROOT/".tools/logic-check"
    return subprocess.run([sys.executable,"-X","utf8","-c",
        "import yowasp_yosys as y; y._run_yosys_argv()",*args],
        cwd=tmp,env=dict(os.environ,PYTHONPATH=str(modules),YOWASP_CACHE_DIR=str(modules/"cache")),
        capture_output=True,text=True,encoding="utf8",timeout=180)

def fn(args,result,expr):
    body=[f"input {name} type:{t}" for name,t in zip("abc",args)]
    body+=["output "+result,"return "+expr]
    return "1 function calc\n"+"\n".join(f"1-{i} {line}" for i,line in enumerate(body,1))

def main(tmp):
    source=tmp/"test.omni"
    rows,commands=[],[]
    def prove(name,src,ref,entry="calc"):
        if isinstance(src,str):
            source.write_text(src,encoding="utf8")
            src=source
        i=len(rows)
        out=tmp/f"out{i}.v"
        cli("build-circuit",src,entry,out)
        assert cli("verify-circuit",src,entry,out)=="OK"
        raw=out.read_bytes()
        m=json.loads(cli("netlist",src,entry))
        assert raw.isascii() and sha(raw)==m["sha256"]
        depths={0:0,1:0}
        ports=[]
        for a,desc in zip("abc",m["inputs"]):
            ports.append(f"input [{len(desc['pins'])-1}:0] {a}")
            for x in desc["pins"]:
                assert x not in depths
                depths[x]=0
        assert len(ports)==len(m["inputs"])
        for g in m["logic"]:
            p,x,y=g["pin"],g["a"],g["b"]
            assert p not in depths and x<=y<p and g["path"] and g["line"]>=1
            depths[p]=1+max(depths[x],depths[y])
        assert len(m["logic"])==m["gates"]
        assert max(depths[p] for p in [*m["out"],m.get("failed",0)])==m["depth"]
        check="module test("+",".join(ports+["output ok"])+");\n"
        check+=f"wire [{len(m['out'])-1}:0] q; wire e;\n"
        check+="omnis instance0("+",".join(list("abc"[:len(ports)])+(["e"] if "failed" in m else [])+["q"])+");\n"
        check+=ref+"\nendmodule\n"
        (tmp/f"m{i}.v").write_text(check,encoding="ascii")
        commands.append(f"design -reset\nread_verilog out{i}.v m{i}.v\nprep -top test -flatten\ncheck -assert\nsat -verify -prove ok 1 -timeout 20\n")
        rows.append(dict(name=name,hdl_sha256=sha(raw),source_sha256=sha(src.read_bytes()),
                         reference=check,depth=m["depth"],gates=m["gates"],bytes=len(raw),
                         input_bits=sum(len(p["pins"]) for p in m["inputs"])))
        return m

    views=0
    for name,ref,width in [
            ("한자리덧셈","assign ok = q == ({1'b0,a}+b+c);",1),
            ("여덟자리덧셈","assign ok = !e && q == ({1'b0,a}+b);",8)]:
        src=ROOT/"examples/circuits"/(name+".omni")
        m=prove(name,src,ref,name)
        assert [len(p["pins"]) for p in m["inputs"]]==([1,1,1] if width==1 else [8,8])
        assert len(m["out"])==(2 if width==1 else 9)
        assert m["gates"]==(5 if width==1 else 37)
        if width==8: assert m["failed"]==0
        for xs in itertools.product(([0,1] if width==1 else [0,127,128,255]),repeat=len(m["inputs"])):
            pins=[f"0b{x:0{width}b}" for x in xs]
            want=f"0b{sum(xs):02b}" if width==1 else f"성공({sum(xs)})"
            assert cli("sim-circuit",src,name,*pins)==want
        assert cli("sim-circuit",src,"주함수")==cli("run",src)
        cli("sim-circuit",src,name,err="E_NET_INPUT")
        cli("sim-circuit",src,name,"0b00",*pins[1:],err="E_NET_INPUT")
        cli("sim-circuit",src,name,"0b1_",*pins[1:],err="E_BITS")
        v=tmp/f"out{len(rows)-1}.v"
        cli("build-circuit",src,name,v,err="E_")
        invalid=tmp/"bad.v"; invalid.write_bytes(v.read_bytes()+b"\n")
        cli("verify-circuit",src,name,invalid,err="E_NET_VERIFY")
        pkg=tmp/(name+".ons")
        cli("pack",pkg,src)
        assert cli("verify-circuit",pkg,name,v)=="OK"
        assert all("id" in g for g in json.loads(cli("netlist",pkg,name))["logic"])
        for lang,style in itertools.product(("ko","en","both"),("--compact","--explicit")):
            dest=tmp/(name+lang+style+".omni")
            cli("unpack",pkg,dest,"--lang",lang,style)
            assert cli("verify-circuit",dest,name,v)=="OK"
            views+=1

    for signed,w in itertools.product((False,True),(1,7,64)):
        t=("signed" if signed else "unsigned")+f"<{w}>"
        checked=f"result<{t},text>"
        for op,sub in [("+",False),("-",True)]:
            ext=lambda x:"{"+(f"{x}[{w-1}]" if signed else "1'b0")+","+x+"}"
            wide=f"wire [{w}:0] r={ext('a')}{op}{ext('b')};\n"
            wide+=f"wire ov=r[{w}]"+(f"^r[{w-1}]" if signed else "")+";\n"
            low=f"r[{w-1}:0]"
            prove(t+op,fn([t,t],checked,"a "+op+" b"),wide+f"assign ok=(e==ov)&&(q==(ov ? {w}'d0 : {low}));")
            if w!=64:
                for mode in ["wrap","saturate"]:
                    expr=t+"."+mode+("_sub" if sub else "_add")+"(a,b)"
                    limit=(f"(r[{w}] ? {w}'d{2**(w-1)} : {w}'d{2**(w-1)-1})" if signed else f"{w}'d{0 if sub else 2**w-1}")
                    rhs=low if mode=="wrap" else f"(ov ? {limit} : {low})"
                    prove(expr,fn([t,t],t,expr),wide+"assign ok=q=="+rhs+";")
    for op,cmp in zip(["=","!=","<",">","<=",">="],["==","!=","<",">","<=",">="]):
        prove(op,fn(["signed<5>"]*2,"boolean",f"(a {op} b)"),
              f"assign ok=q==($signed(a){cmp}$signed(b));")
    for op,w,k in [("shift_left",7,7),("shift_right",64,64),("slice",17,5),("slice",1,1)]:
        prim=f"bits<{k}>" if op=="slice" else "bits"
        expr=f"{prim}.{op}(a,b)"
        end=w-k+1 if op=="slice" else w
        src=fn([f"bits<{w}>","signed<64>"],f"result<bits<{k}>,text>",expr)
        prove(expr,src,f"wire err = b >= {end}; wire [{k-1}:0] x=a {'<<' if op=='shift_left' else '>>'} b; assign ok=(e==err)&&(q==(err ? 0 : x));")
        for count in [end,2**63,2**64-1]:
            assert cli("sim-circuit",source,"calc","0b"+"1"*w,f"0b{count:064b}")=='실패("E_RANGE")'

    test="""1 function calc
1-1 input a type:signed<4>
1-2 input b type:signed<4>
1-3 input c type:boolean
1-4 output result<signed<4>,text>
1-5 if (c and (a < b))
1-5-1 then
1-5-1-1 const x value:propagate(diff(y:b,x:a))
1-5-1-2 return -x
1-5-2 else
1-5-2-1 return ok(a)
2 function diff
2-1 input x type:signed<4>
2-2 input y type:signed<4>
2-3 output result<signed<4>,text>
2-4 return x - y"""
    prove("branch/call/propagate",test,"wire take=c&&($signed(a)<$signed(b)); wire [4:0] d={b[3],b}-{a[3],a}; wire err=take&&(d>7); assign ok=(e==err)&&(q==(err ? 0 : take ? d[3:0] : a));")
    assert cli("sim-circuit",source,"calc","0b1000","0b0111","0b0")=="성공(-8)"
    assert cli("sim-circuit",source,"calc","0b1000","0b0111","0b1")=='실패("E_RANGE")'
    expr="bits.bit_xor(bits.bit_and(a,b),bits.bit_and(b,a))"
    assert prove("reuse",fn(["bits<8>"]*2,"bits<8>",expr),"assign ok=q==0;")["gates"]==0
    for name in ["주함수","범위밖","윗부분","음수해석","양수해석"]:
        p=ROOT/"examples/circuits/불빛.omni"
        assert cli("sim-circuit",p,name)==cli("run",p,name)
    for src,code in [
            (fn([],"bits<1>","calc()"),"E_NET_CYCLE"),
            (fn(["integer"],"integer","a"),"E_NET_TYPE"),
            ("1 function calc\n1-1 output bits<1>\n1-2 loop mode:times count:3\n1-2-1 continue\n1-3 return 0b1","E_NET_OP"),
            ("1 function calc\n1-1 output bits<1>\n1-2 return next0()\n"+
             "".join(f"{j+2} function next{j}\n{j+2}-1 output bits<1>\n{j+2}-2 return next{j+1}()\n" for j in range(49))+
             "51 function next49\n51-1 output bits<1>\n51-2 return 0b1","E_NET_LIMIT"),
            (fn(["unsigned<4>"]*2,"result<unsigned<4>,text>","a * b"),"E_NET_OP")]:
        source.write_text(src,encoding="utf8")
        dest=tmp/"missing.v"; cli("build-circuit",source,"calc",dest,err=code)
        assert not dest.exists()

    script=tmp/"proof.ys"
    script.write_text("\n".join(commands),encoding="ascii")
    result=yosys(tmp,"-Q","-s",script.name)
    success=result.stdout.count("SAT proof finished - no model found: SUCCESS!")
    assert result.returncode==0 and success==len(rows),(success,result.stdout[-1000:],result.stderr[-1000:])
    # A counterexample must fail the exact same test.
    (tmp/"m0.v").write_text(rows[0]["reference"].replace("+b+c","+b"),encoding="ascii")
    script.write_text(commands[0],encoding="ascii")
    bad=yosys(tmp,"-Q","-s",script.name)
    assert bad.returncode!=0 and "proof did fail" in bad.stderr,bad.stderr[-600:]
    return dict(passed=True,executable_sha256=sha(EXE.read_bytes()),version=yosys(tmp,"-V").stdout.strip(),
                sat=success,negative_control=True,views=views,cases=rows)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        result=main(Path(tmp))
    EXE.with_name(EXE.stem+"-circuits.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(result["version"],result["sat"],"proofs, negative control OK")

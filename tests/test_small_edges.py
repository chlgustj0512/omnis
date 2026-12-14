"""All helper root combinations, caller diagnostics, and one-word boundary tests."""
from test_build_small import (ROOT,TOOL,FRESH,STRESS,ok,read,save,json,Path,tempfile,tools,digest,independent,
                              failed,match,program,SMALL,reachable)
from test_build_routes import execute

def limits(w):
    # Vary the number of instructions to materialize the first literal by
    # one word, keeping the rest of the program and its answer unchanged.
    base=10**117
    p=w/"limit.omni";stats={}
    for delta in (2048,2049,4194305):
        src=("1 function main\n1-1 output integer\n1-2 var n type:integer value:0\n"+
             "".join(f"1-{i+3} set target:n value:{base+(delta if i==0 else 0)}\n" for i in range(3910))+
             "1-3913 return n\n")
        p.write_bytes(src.encode())
        b=w/f"{delta}.bin"
        for exe,args in [(TOOL,("build",p,b,"--rv64")),(FRESH,("build-rv64",p,b))]:
            proc=execute(exe,*args,"--exact")
            assert proc.returncode and b"E_RV_LIMIT" in proc.stderr and not b.exists()
            if delta==4194305:
                proc=execute(exe,*args,SMALL)
                assert proc.returncode and b"E_RV_LIMIT" in proc.stderr and not b.exists()
        if delta==4194305:
            stats[str(delta)]="E_RV_LIMIT";continue
        ok(TOOL,"build",p,b,"--rv64",SMALL)
        assert b.stat().st_size==1048576-4*(delta==2048)
        assert independent(b.read_bytes())[0]==str(base)
        match(str(base),FRESH,"verify-rv64",b,p,SMALL)
        stats[str(delta)]=dict(source=digest(p),code=digest(b),bytes=b.stat().st_size)
    return stats

def combinations(w):
    samples=[("-7","-7"),("8%3","2"),("8/3","8/3"),("8*3","24"),("8-3","5"),("8+3","11"),("8^3","512")]
    results={}
    for mask in range(256):
        p=w/"mix.omni"
        statements=["output rational","var x type:rational value:1"]
        expected="1"
        for i,(expr,value) in enumerate(samples):
            if mask>>i&1:
                statements.append("set target:x value:("+expr+")")
                expected=value
        if mask&128:
            statements+=["if x=0"]
            k=len(statements)
            body="".join(f"1-{j} {line}\n" for j,line in enumerate(statements,1))
            body+=f"1-{k}-1 then\n1-{k}-1-1 return 0\n1-{k}-2 else\n1-{k}-2-1 return x\n"
        else:
            statements.append("return x")
            body="".join(f"1-{j} {line}\n" for j,line in enumerate(statements,1))
        p.write_bytes(("1 function main\n"+body).encode())
        a=w/f"{mask}.bin";b=w/f"{mask}s.bin"
        ok(FRESH,"build-rv64",p,a,"--exact")
        ok(TOOL,"build",p,b,"--rv64",SMALL)
        m=json.loads(ok(FRESH,"map-rv64",p,SMALL))
        cut=m["arithmeticStart"]-m["base"]
        u,v=a.read_bytes(),b.read_bytes()
        assert reachable(u,v,cut)==mask.bit_count()
        ran=independent(v)
        assert independent(u)==ran and ran[0]==expected
        assert len(u)-len(v)==m["omittedBytes"] and m["sha256"]==digest(b)
        results[str(mask)]=dict(full=len(u),small=len(v),code=digest(b),source=digest(p),result=expected)
    assert results["255"]["full"]==results["255"]["small"]
    return results

def errors(w):
    p=w/"p.omni";p.write_bytes(program("2^100").encode())
    a=w/"a.bin";b=w/"b.bin"
    ok(TOOL,"build",p,a,"--rv64","--exact")
    ok(TOOL,"build",p,b,"--rv64",SMALL)
    for exe in (TOOL,FRESH):
        failed("E_RV_MISMATCH",exe,"verify-rv64",a,p,SMALL)
        failed("E_RV_MISMATCH",exe,"verify-rv64",b,p,"--exact")
        for pair in ((SMALL,SMALL),(SMALL,"--exact"),("--exact",SMALL)):
            failed("E_ARGUMENT",exe,"map-rv64",p,*pair)
    failed("E_ARGUMENT",TOOL,"build",p,w/"bad.obc",SMALL)
    assert not (w/"bad.obc").exists()
    tampered=bytearray(b.read_bytes());tampered[-3]^=1
    broken=w/"broken.bin";broken.write_bytes(tampered)
    failed("E_RV_MISMATCH",TOOL,"verify-rv64",broken,p,SMALL)
    return 12
def collect(w):
    controls=errors(w);print("PASS",controls,"rejections",flush=True)
    bounds=limits(w);print("PASS 1 MiB boundary",flush=True)
    rows=combinations(w)
    return dict(toolSha256=tools(),rejections=controls,limits=bounds,subsets=rows)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=collect(Path(folder))
        save("small-edges",result);print("PASS 256 combinations")

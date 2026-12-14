"""Reproducible #35 gap and exact VM results, for the next native milestone."""
from test_build_demand import ROOT,TOOL,FRESH,STRESS,execute,ok,tools,save,digest,tempfile,Path

PROBES=[
    ("positive","17 % 5","2"),("negative","-17 % 5","-2"),
    ("negativeDivisor","17 % -5","2"),("bothNegative","-17 % -5","-2"),
    ("minimum","(-9223372036854775808) % (-1)","0"),
    ("minimumDivisor","17 % (-9223372036854775808)","17"),
    ("zero","17 % 0","E_ZERO_DIVIDE")]

def baseline(w):
    items={}
    for name,expr,expected in PROBES:
        p=w/(name+".omni")
        p.write_bytes(("1 function main\n1-1 output integer\n1-2 return "+expr+"\n").encode())
        images=set()
        for k,exe in enumerate((TOOL,FRESH,STRESS)):
            b=w/f"{name}{k}.obc";d=w/f"{name}{k}.bin"
            ok(exe,"build",p,b)
            images.add(digest(b))
            r=execute(exe,"run",b)
            if expected=="E_ZERO_DIVIDE":assert r.returncode==2 and expected.encode() in r.stderr and not r.stdout
            else:assert r.returncode==0 and not r.stderr and r.stdout.decode().strip()==expected
            args=("build",p,d,"--rv64") if k==0 else ("build-rv64",p,d)
            native=execute(exe,*args)
            assert native.returncode==2 and b"E_RV_OP" in native.stderr and not d.exists(),native.stderr
        image,=images
        items[name]=dict(expr=expr,vm=expected,native="E_RV_OP",image=image)
    return dict(toolSha256=tools(),fresh=digest(FRESH),stress=digest(STRESS),cases=items)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        record=baseline(Path(folder))
        save("remainder-baseline",record);print("PASS",len(record["cases"]),"VM vs missing native operator")

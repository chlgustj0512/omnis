"""Test a cold install, a reproducible rebuild, mixed user options and program receipts."""
from test_number_reader import (ROOT,OUT,STAGE,FILES,PACKAGE,PROGRAM,NUM,EXAMPLE,MODULES,LIB,SOURCES,
                                Path,tempfile,get,save,digest,run,table,json,check_table)
from test_amounts import run_sum
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess
NAME="OMNIS_정확한합계_Windows-x64.zip"
SCRIPT=SOURCES/"표계산.ps1"
README=SOURCES/"표계산안내.txt"

def files():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",*MODULES,EXAMPLE,PACKAGE,PROGRAM,NUM,SCRIPT,README]

def inspect(w,archive):
    dest=w/"표 계산";dest.mkdir()
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(files())
        for f in files():
            data=z.read(f.name);assert data==f.read_bytes()
            (dest/f.name).write_bytes(data)
    initial={x.name:digest(x) for x in dest.iterdir()}
    tool=dest/FILES[0]
    for src,output in [(PACKAGE,PROGRAM),(LIB,NUM)]:
        rebuilt=w/("새로"+output.name)
        run(tool,"build",dest/src.name,rebuilt)
        assert digest(rebuilt)==digest(output)
    pkg=w/"새 묶음.ons";program=w/"새 묶음.obc"
    run(tool,"pack",pkg,*(dest/x.name for x in MODULES))
    run(tool,"build",pkg,program)
    ref=get("amounts")["choices"][0]
    assert run_sum(dest/EXAMPLE.name,tool=tool,image=program,opts={"where":[("상태","확정")]})==ref["reply"]
    outside=w/"다른 표.tsv"
    external=table([["name","amount","qty","memo"],["001","1/3","3",""],["2026-10-03","1.2","-1",'한\t"잔"']],sep="\t")
    outside.write_bytes(external)
    f=w/"어긋난 표.csv"
    checks={}
    def check(label,opts,want,fail=False,raw=None):
        args=["pwsh","-NoProfile","-NonInteractive"]
        if raw is None:args+=["-File",dest/SCRIPT.name,*opts]
        else:args+=["-Command","& ./표계산.ps1 "+raw]
        p=subprocess.run(args,capture_output=True,cwd=dest,timeout=45)
        out=p.stdout.decode().strip();err=p.stderr.decode().strip()
        assert bool(p.returncode)==bool(err)==fail and all(x in (err if fail else out) for x in want),(label,out,err)
        if fail:assert not out,(label,out)
        checks[label]=dict(failure=fail,checked=want,output=out)
        return out
    check("default",[],['"차"   3건   3/10','"물"   1건   0',"총합   13/10"])
    assert json.loads(check("json",["-원문"],["omnis-fold-rows"]))==ref["reply"]
    check("held",["-조건열","상태","-조건값","보류"],["총합   1/2"])
    check("zero",[],["총합   0","선택한 행   1"],raw="-조건열 상태,상품 -조건값 확정,물")
    check("none",["-조건열","상태","-조건값","취소"],["총합   없음","선택한 행   0"])
    check("full",["-파일",EXAMPLE,"-숫자열","단가","-곱할열","수량","-묶을열","상품"],["총합   9/5"])
    check("limit",["-항목한도","1"],["E_SUM_GROUPS"],True)
    check("unknown",["-숫자열","이름"],["E_QUERY_COLUMN"],True)
    check("missing",["-파일",EXAMPLE],["-숫자열"],True)
    check("arity",[],["같은 수"],True,raw="-조건열 상태,상품 -조건값 확정")
    opts=["-File",outside,"-탭","-Amount","amount","-Quantity","qty","-Group","name"]
    check("mixed",opts,['"001"','"2026-10-03"',"총합   -1/5"])
    check("blank",opts+["-Column","memo","-Value",""],["총합   1"])
    check("literal",opts+["-Column","memo","-Value",'한\t"잔"'],["총합   -6/5"])
    check("safe",opts+["-Column","memo","-Value",'")],가짜호출()'],["총합   없음"])
    for name,unit,qty,code,col in [("decimal","1","1.5","E_NUM_SYNTAX","수량"),
              ("empty","","0","E_NUM_EMPTY","단가"),("denominator","1/0","0","E_ZERO_DIVIDE","단가")]:
        f.write_bytes(table([["단가","수량"],["1","1"],[unit,qty]]))
        check(name,["-파일",f,"-숫자열","단가","-곱할열","수량"],[code,"2행",col],True)
    assert initial=={x.name:digest(x) for x in dest.iterdir()} and outside.read_bytes()==external
    return checks

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);a=w/NAME
        with ZipFile(a,"w") as z:
            for file in files():
                z.writestr(ZipInfo(file.name,(2026,12,13,0,0,0)),file.read_bytes(),compress_type=ZIP_DEFLATED)
        results=inspect(w,a)
        if (OUT/NAME).exists():assert digest(OUT/NAME)==digest(a)
        else:(OUT/NAME).write_bytes(a.read_bytes())
    save("package",dict(files={p.name:digest(p) for p in files()},checks=results,archive=NAME,
                        sha256=digest(OUT/NAME),bytes=(OUT/NAME).stat().st_size))
    print("PASS",len(results),digest(OUT/NAME))

if __name__=="__main__":main()

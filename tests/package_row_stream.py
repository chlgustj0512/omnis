"""Run the example from a fresh extraction and try data outside the bundle."""
from test_row_stream import (get,save,PROGRAM,PACKAGE,SOURCES,APP,LIB,EXAMPLE,OUT,STAGE,FILES,ROOT,
                             Path,tempfile,run,cmd,COUNT,terms,report,val,table,digest,subprocess)
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

NAME="OMNIS_표읽기_Windows-x64.zip"
SCRIPT=SOURCES/"표찾기.ps1"
README=SOURCES/"표읽기안내.txt"
LAST=SOURCES/"마지막행.omni"; LAST_IMAGE=OUT/"마지막행.obc"
def files():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
        ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",SCRIPT,README,PROGRAM,PACKAGE,APP,LIB,EXAMPLE,LAST,LAST_IMAGE]

def inspect(w,archive):
    dest=w/"처음 읽기";dest.mkdir()
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(files())
        for f in files():
            data=z.read(f.name);assert data==f.read_bytes()
            (dest/f.name).write_bytes(data)
    tool=dest/FILES[0]
    saved=w/"program.obc";pkg=w/"새표.ons"
    run(tool,"build",dest/PACKAGE.name,saved)
    assert digest(saved)==digest(PROGRAM)
    run(tool,"pack",pkg,dest/LIB.name,dest/APP.name)
    rebuilt=w/"새표.obc"
    run(tool,"build",pkg,rebuilt)
    assert val(report(tool,rebuilt,COUNT,dest/EXAMPLE.name,"--arg",terms([("상품","차")])))==3
    outside=w/"다른 표.tsv"
    outside.write_bytes(table([["name","memo"],["우유",""],["차",'한\t"잔"'],["우유","2026-10-03"]],sep="\t"))
    f=w/"어긋난 표.csv";f.write_bytes(b"k\nx\nx,y")
    initial={x.name:digest(x) for x in dest.iterdir()}
    checks={}
    def check(label,opts,want,fail=False,raw=None):
        args=["pwsh","-NoProfile","-NonInteractive"]
        if raw is None:args+=["-File",dest/SCRIPT.name,*opts]
        else:args+=["-Command","& ./표찾기.ps1 "+raw]
        p=subprocess.run(args,capture_output=True,cwd=dest,timeout=45)
        out=p.stdout.decode().strip();err=p.stderr.decode().strip()
        assert bool(p.returncode)==bool(err)==fail and want in (err if fail else out),(label,out,err)
        if fail:assert not out,(label,out)
        checks[label]=dict(failure=fail,checked=want,output=out)
    check("count",[],"3개")
    check("search",[],"2, 5",raw="-열 상품,주문 -값 차,추가 -개수 2")
    check("many",[],"E_QUERY_MANY",True,raw="-열 상품,주문 -값 차,추가 -개수 1")
    check("few",["-열","상품","-값","차","-개수","4"],"E_QUERY_FEW",True)
    check("mixed",["-Column","상품","-값","물","-Count","1"],"행   3 ")
    check("date",["-File",outside,"-Tsv","-Column","memo","-Value","2026-10-03","-Count","1"],"행   3 ")
    check("empty",["-파일",outside,"-탭","-열","memo","-값",""],"1개")
    check("literal",["-파일",outside,"-탭","-열","memo","-값",'한\t"잔"'],"1개")
    check("injection",["-열","상품","-값",'차")],악의적호출()'],"0개")
    check("duplicate",[],"E_QUERY_REPEAT",True,raw="-열 상품,상품 -값 차,차")
    check("arity",[],"같은 수",True,raw="-열 상품,주문 -값 차")
    check("unknown",["-열","제품","-값","차"],"E_QUERY_COLUMN",True)
    check("budget",["-행바이트","5"],"E_ROWS_SIZE",True)
    check("lateWidth",["-파일",f,"-열","k","-값","x","-개수","1"],"E_ROWS_WIDTH",True)
    final=w/"last.obc"
    run(tool,"build",dest/LAST.name,final)
    assert digest(final)==digest(LAST_IMAGE)
    for label,body,row in [("header",b"a\n",None),("blankRow",b"a\n\n",[""]),
                           ("emptyRow",b"a,b\n,\n",["",""]),("last",EXAMPLE.read_bytes(),["기본","우유","함","재주문"])]:
        x=w/(label+".csv")
        x.write_bytes(body)
        res=report(tool,final,("시작","갱신","완료"),x)
        value=res["root"]["payload"]
        assert value["tag"]==("none" if row is None else "some")
        if row is not None:assert [v["value"] for v in value["payload"]["list"]]==row
        checks[label]=dict(rows=res["rows"],result=value)
    assert initial=={x.name:digest(x) for x in dest.iterdir()}
    return checks

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);a=w/NAME
        with ZipFile(a,"w") as z:
            for file in files():
                z.writestr(ZipInfo(file.name,(2026,12,13,0,0,0)),file.read_bytes(),compress_type=ZIP_DEFLATED)
        results=inspect(w,a)
        (OUT/NAME).write_bytes(a.read_bytes())
    save("package",dict(files={p.name:digest(p) for p in files()},checks=results,archive=NAME,
                        sha256=digest(OUT/NAME),bytes=(OUT/NAME).stat().st_size))
    print("PASS",len(results),digest(OUT/NAME))

if __name__=="__main__":main()

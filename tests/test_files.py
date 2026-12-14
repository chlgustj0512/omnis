"""Observe scoped reader lifetime and typed failures at the native CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

from source_fixture import pin

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/files/첫바이트.omni"
SOURCE, READER, ERROR = "file.source", "file.reader", "file.error"
BYTE = "option<integer>"
RBYTE = f"result<{BYTE},{ERROR}>"
OPEN = "const r value:propagate(file.open_read(inputFile))"


def fn(n, name, args, output, body):
    lines = [f"{n} function {name}"]
    for j, (arg, typ) in enumerate(args, 1):
        lines.append(f"{n}-{j} input {arg} type:{typ}")
    lines.append(f"{n}-{len(args)+1} output {output}")
    for j, statement in enumerate(body, len(args)+2):
        path = f"{n}-{j}"
        lines.append(f"{path} {statement}".replace("@", path))
    return "\n".join(lines) + "\n"


def entry(output=BYTE, error=ERROR, args=(("inputFile", SOURCE),), extra=(), budget=""):
    wait = f"result<{output},task_reason<{error}>>"
    call = "body(" + ",".join(f"{name}:{name}" for name,_ in args) + ")"
    return fn(9,"main",args,f"result<{wait},task.start_error>",[
        f"const g value:propagate(task.scope({call}{budget}))",*extra,"return ok(task.wait(g))"])


def proc(*args, error=None):
    p = subprocess.run(args,capture_output=True,encoding="utf8",timeout=35)
    if error:
        assert p.returncode and error in p.stderr,(args,p.stderr)
    else:
        assert not p.returncode,(args,p.stdout,p.stderr)
    return p


def suite(tmp, exe, probe):
    data = tmp/"첫 입력.bin"
    data.write_bytes(bytes([0,65,255]))
    other = tmp/"둘째 입력.bin"
    other.write_bytes(b"z")
    empty = tmp/"빈 입력.bin"
    empty.write_bytes(b"")
    cases, faults = {}, {}

    def verify(name, source, want, files=(data,), order=(), opens=1):
        folder=tmp/name
        folder.mkdir()
        raw, package, image = (folder/n for n in ("source.omni","package.ons","image.obc"))
        raw.write_bytes(pin(source,"file/"+name,0,True).encode())
        grants=[v for path in files for v in ("--read-file",path)]
        proc(exe,"check",raw)
        proc(exe,"pack",package,raw)
        proc(exe,"build",package,image)
        proc(exe,"check",image)
        assert image.read_bytes()[8]==11
        for action, file in (("run",raw),("run-ir",raw),("run",package),("run",image)):
            value=proc(exe,action,file,*grants).stdout.strip()
            assert value==want,(name,action,value,want)
        traces=[[json.loads(line) for line in proc(exe,"trace-tasks",file,*grants).stdout.splitlines()]
                for file in (raw,package,image)]
        assert traces[0]==traces[1]==traces[2]
        rows=traces[0]
        actual=[(r["event"],r["ticket"]) for r in rows[:-1]]
        starts=[uid for tag,uid in actual if tag=="file-open"]
        ends=[uid for tag,uid in actual if tag=="file-close"]
        assert len(starts)==opens and sorted(starts)==sorted(ends) and len(set(starts))==opens
        for uid in starts:
            assert actual.index(("cleanup-register",uid))<actual.index(("file-open",uid))<actual.index(("cleanup-run",uid))<actual.index(("file-close",uid))<actual.index(("done",uid))
        indices=[actual.index(event) for event in order]
        assert indices==sorted(indices),(name,actual)
        cases[name]={"value":want,"trace":rows,"source_sha256":digest(raw),"image_sha256":digest(image)}
        if probe:
            p=proc(probe,"real","run",image,*grants)
            audit=json.loads(p.stderr)
            assert p.stdout.strip()==want and audit["acquired"]==audit["closed"]==opens and not audit["remaining"]
            cases[name]["observed_os_handles"]=audit
        return package,image

    def read_program(offset):
        return fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,f"return file.byte_at(r,{offset})"])+entry()

    def at(n): return "성공(성공("+n+"))"
    for name,offset,value in [("zero-byte","0","있음(0)"),("byte255","2","있음(255)"),("at-end","3","없음"),
                              ("wide-offset","4294967297","없음")]:
        verify(name,read_program(offset),at(value))
    verify("empty",read_program(0),at("없음"),(empty,))
    for key,offset in (("negative","-1"),("overflow","9223372036854775808")):
        verify(key,read_program(offset),"성공(실패(실행실패(파일위치범위밖)))")
    example,image=verify("korean",EXAMPLE.read_text(encoding="utf8"),at("있음(79)"),(ROOT/"examples/files/인사.txt",))
    src=fn(1,"main",[("inputFile",SOURCE)],f"result<{READER},{ERROR}>",["return file.open_read(inputFile)"])
    verify("no-scope",src,"실패(읽기구역없음)",opens=0)
    both=[("inputFile",SOURCE),("second",SOURCE)]
    body=fn(1,"body",both,"result<list<option<integer>>,file.error>",[
        OPEN,"const s value:propagate(file.open_read(second))","const a value:propagate(file.byte_at(r,1))",
        "const b value:propagate(file.byte_at(s,0))","return ok(list<option<integer>>.of(a,b))"])
    verify("two-grants",body+entry("list<option<integer>>",args=both),at("[있음(65), 있음(122)]"),(data,other),
           (("file-close",3),("file-close",2),("done",1)),2)
    verify("same-file-twice",body+entry("list<option<integer>>",args=both),at("[있음(65), 있음(0)]"),(data,data),
           (("file-close",3),("file-close",2)),2)
    def inspect_error(member,output,offset,fallback):
        return fn(1,"body",[("inputFile",SOURCE)],f"result<{output},file.error>",[OPEN,
            f"대조 값:file.byte_at(r,{offset})\n@-1 경우 패턴:실패(why)\n@-1-1 return ok(file.{member}(why))"
            f"\n@-2 경우 패턴:성공(v)\n@-2-1 return ok({fallback})"]) + entry(output)
    verify("error-code",inspect_error("error_code","text",-1,'""'),at('"offset_range"'))
    verify("no-os-code",inspect_error("os_code",BYTE,-1,"option<integer>.none()"),at("없음"))
    proc(exe,"run",image,error="E_ENTRY")
    proc(exe,"run",image,"--read-file",data,"--read-file",other,error="E_ENTRY")
    proc(exe,"run",image,"--read-file",tmp/"미등록.bin",error="E_FILE_GRANT")
    proc(exe,"run",image,"--read-file",tmp,error="E_FILE_GRANT")
    proc(exe,"run",image,"--read-file","NUL",error="E_FILE_GRANT")
    assert data.read_bytes()==bytes([0,65,255]) and other.read_bytes()==b"z"
    long=[f"const s{k} value:{k}" for k in range(130)]
    work=fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,*long,"return file.byte_at(r,0)"])
    verify("zero-fuel",work+entry(budget=",0"),"성공(실패(작업중단(자원중단)))",opens=0)
    verify("body-budget",work+entry(budget=",32"),"성공(실패(작업중단(자원중단)))",
           order=(("file-close",2),("resource",1),("read",1)))
    pause=[f"const gap{k} value:{k}" for k in range(22)]
    verify("cancel",work+entry(extra=[*pause,"const stop value:task.cancel(g)"]),"성공(실패(작업중단(취소)))",
           order=(("file-open",2),("cancel",1),("file-close",2),("cancelled",1),("read",1)))
    pick=fn(1,"pick",[("inputFile",SOURCE)],f"result<{READER},{ERROR}>",["return file.open_read(inputFile)"])
    read_old=fn(2,"again",[("inputFile",SOURCE),("old",READER)],RBYTE,[OPEN,"return file.byte_at(old,0)"])
    stale=fn(9,"main",[("inputFile",SOURCE)],f"result<result<{BYTE},task_reason<{ERROR}>>,task.start_error>",[
        "const g value:propagate(task.scope(pick(inputFile:inputFile)))",
        "대조 값:task.wait(g)\n@-1 경우 패턴:실패(why)\n@-1-1 return ok(err(why))"
        "\n@-2 경우 패턴:성공(old)\n@-2-1 const againTicket value:propagate(task.scope(again(inputFile:inputFile,old:old)))"
        "\n@-2-2 return ok(task.wait(againTicket))"])
    verify("reused-slot",pick+read_old+stale,"성공(실패(실행실패(읽기표만료)))",
           order=(("file-close",2),("file-open",4),("file-close",4)),opens=2)
    cb=fn(2,"cleanupReader",[("old",READER)],RBYTE,["return file.byte_at(old,2)"])
    # Convert registration failure into an explicit branch with the file
    # result type. In the successful case cleanup reads before native close.
    borrow=fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,
        "대조 값:task.cleanup(cleanupReader(old:r))\n@-1 경우 패턴:실패(why)\n@-1-1 return ok(option<integer>.none())"
        "\n@-2 경우 패턴:성공(accepted)\n@-2-1 return file.byte_at(r,1)"])
    verify("cleanup-borrows",cb+borrow+entry(),at("있음(65)"),order=(("cleanup-run",3),("done",3),("file-close",2)))
    full=fn(1,"body",[("inputFile",SOURCE)],RBYTE,["loop mode:times count:64\n@-1 "+OPEN,"return ok(option<integer>.none())"])
    verify("capacity",full+entry(),"성공(실패(실행실패(읽기공간부족)))",opens=63)
    views={}
    for lang in ("en","ko","both"):
        for mode in ("explicit","compact"):
            shown=tmp/(lang+"-"+mode+".omni"); packed=shown.with_suffix(".ons")
            proc(exe,"unpack",example,shown,"--lang",lang,"--"+mode);proc(exe,"pack",packed,shown)
            assert packed.read_bytes()==example.read_bytes()
            assert proc(exe,"run",shown,"--read-file",data).stdout.strip()==at("있음(0)")
            views[lang+"-"+mode]=digest(shown)
    # Lock an imported callback that uses host I/O through its argument.
    lib=tmp/"library.omni"
    lib.write_text(fn(1,"readFirst",[("inputFile",SOURCE)],RBYTE,[OPEN,"return file.byte_at(r,2)"])
                   .replace("function readFirst","function readFirst module:M visibility:public"),encoding="utf8")
    libpkg,lock,linked=(tmp/n for n in ("library.ons","select.lock","linked.obc"))
    proc(exe,"pack",libpkg,lib); proc(exe,"lock",lock,libpkg,"M","Selected")
    app=tmp/"app.omni";app.write_text(entry().replace("scope(body(", "scope(Selected::readFirst("),encoding="utf8")
    proc(exe,"link",linked,lock,app,libpkg);proc(exe,"verify-link",linked,lock,app,libpkg)
    assert proc(exe,"run",linked,"main","--read-file",data).stdout.strip()==at("있음(255)")
    legacy=tmp/"legacy.omni"
    legacy.write_text('1 record file\n1-1 field open_read type:integer\n'
                      '2 function source\n2-1 input 파일 type:file\n2-2 output integer\n2-3 return 파일.open_read\n'
                      '3 function main\n3-1 output integer\n3-2 return source(파일:file(open_read:8))\n',encoding="utf8")
    legacy_pkg=legacy.with_suffix(".ons");proc(exe,"pack",legacy_pkg,legacy)
    for lang in ("en","ko","both"):
        projected=tmp/("legacy-"+lang+".omni");proc(exe,"unpack",legacy_pkg,projected,"--lang",lang,"--compact")
        assert proc(exe,"run",projected).stdout.strip()=="8"
    old=ROOT/"output/seed-0.23-dev-cleanup/정리순서.obc"
    assert old.read_bytes()[8]==10 and "정리문제" in proc(exe,"run",old).stdout
    for file,version in ((image,10),(old,11)):
        raw=bytearray(file.read_bytes()[:-64]);raw[8]=version
        bad=tmp/"profile.obc";bad.write_bytes(raw+hashlib.sha256(raw).hexdigest().encode())
        proc(exe,"check",bad,error="E_OBC")
    wrong=tmp/"wrong.omni"
    wrong.write_text(fn(1,"main",[],f"result<{READER},{ERROR}>",['return file.open_read("인사.txt")']),encoding="utf8")
    proc(exe,"check",wrong,error="E_FILE_TYPE")
    if probe:
        for k in range(1,5):
            p=proc(probe,"reserve"+str(k),"run",image,"--read-file",data)
            audit=json.loads(p.stderr)
            assert p.stdout.strip()=="성공(실패(실행실패(읽기공간부족)))" and audit["copy_attempts"]==audit["acquired"]==audit["remaining"]==0
            faults["reserve"+str(k)]={"result":p.stdout.strip(),"kernel":audit}
        for mode,expected in [("copy","읽기열기실패(Win32 4)"),("read","파일읽기실패(Win32 30)"),("close","하위작업실패")]:
            p=proc(probe,mode,"trace-tasks",image,"--read-file",data)
            rows=[json.loads(s) for s in p.stdout.splitlines()]
            assert expected in rows[-1]["value"]
            audit=json.loads(p.stderr)
            assert audit["copy_attempts"]==1 and audit["acquired"]==int(mode!="copy")
            assert audit["closed"]==int(mode=="read") and audit["remaining"]==audit["close_failures"]==int(mode=="close")
            faults[mode]={"result":rows[-1]["value"],"kernel":audit}
        # The same program inspects the stored cleanup error even when its
        # body also failed. This avoids mistaking a printed event for a value.
        report_type="option<list<task.issue>>"
        query=fn(9,"main",[("inputFile",SOURCE)],f"result<{report_type},task.start_error>",[
            "const g value:propagate(task.scope(body(inputFile:inputFile)))",
            "대조 값:task.wait(g)\n@-1 경우 패턴:성공(v)\n@-1-1 return ok(task.issues(g))"
            "\n@-2 경우 패턴:실패(why)\n@-2-1 return ok(task.issues(g))"])
        diagnostic=tmp/"issues.omni"
        diagnostic.write_text(fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,"return file.byte_at(r,-1)"])+query,encoding="utf8")
        p=proc(probe,"close","run",diagnostic,"--read-file",data)
        assert p.stdout.strip()=="성공(있음([정리문제(2, 실행실패(파일닫기실패(Win32 31)))]))"
        primary=proc(probe,"close","run",tmp/"negative/image.obc","--read-file",data)
        assert primary.stdout.strip()=="성공(실패(실행실패(파일위치범위밖)))"
        faults["body-and-close"]={"issues":p.stdout.strip(),"primary":primary.stdout.strip(),"kernel":json.loads(p.stderr)}
        diagnostic.write_text(inspect_error("os_code",BYTE,0,"option<integer>.none()"),encoding="utf8")
        p=proc(probe,"read","run",diagnostic,"--read-file",data)
        assert p.stdout.strip()==at("있음(30)")
        faults["read-os-code"]={"result":p.stdout.strip(),"kernel":json.loads(p.stderr)}
        # A rename after the grant, before the lease: read the selected file,
        # then check that a fresh invocation sees the replacement.
        chosen=tmp/"selected.bin"; renamed=tmp/"archived.bin"
        chosen.write_bytes(b"A")
        with subprocess.Popen([probe,"barrier","run",image,"--read-file",chosen],stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE) as child:
            with ThreadPoolExecutor(1) as pool:
                ready=pool.submit(child.stderr.readline)
                try:
                    assert ready.result(timeout=10).strip()==b"GRANT-READY"
                    chosen.rename(renamed); chosen.write_bytes(b"B")
                    out,err=child.communicate(input=b"1\n",timeout=15)
                finally:
                    if child.poll() is None: child.kill()
        assert child.returncode==0 and out.decode().strip()==at("있음(65)") and renamed.read_bytes()==b"A"
        assert proc(exe,"run",image,"--read-file",chosen).stdout.strip()==at("있음(66)")
        faults["replaced-path"]={"pinned_byte":65,"fresh_grant_byte":66,"kernel":json.loads(err)}
        # A fatal evaluator diagnostic bypasses the ordinary scope result.
        # Observe the process exit handler while this process is still live.
        fatal=tmp/"fatal.omni"
        fatal.write_text(fn(1,"body",[("inputFile",SOURCE)],RBYTE,[
            OPEN,"var divisor type:integer value:0","const boom value:10 % divisor","return file.byte_at(r,boom)"]) + entry(),encoding="utf8")
        p=proc(probe,"real","run",fatal,"--read-file",data,error="E_ZERO_DIVIDE")
        audit=json.loads(p.stderr.splitlines()[-1])
        assert audit["acquired"]==audit["closed"]==1 and not audit["remaining"]
        faults["fatal-exit"]={"diagnostic":"E_ZERO_DIVIDE","kernel":audit}
    return {"cases":cases,"views":views,"host_checks":faults,"linked_program":at("있음(255)"),
            "legacy_name_views":3,"executable_sha256":digest(exe),"passed":True}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--probe",type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=suite(Path(folder),args.exe.resolve(),args.probe.resolve() if args.probe else None)
    dest=ROOT/"build"/(args.exe.stem+"-files.json")
    dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(report["cases"]),"file programs,",len(report["views"]),"views,",len(report["host_checks"]),"additional host checks")

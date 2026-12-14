"""Exercise the seven wire operations absent from the 72-program suite.
Use real failure/stop/cleanup and file capabilities to produce typed values."""
from test_instruction import ROOT,BEFORE,EXE,get,save,digest,Path,tempfile,sys,stats,checked
from decode_instructions import decode,OPS
from test_tasks import WORK
from test_task_scopes import func,handle_wait,ISSUES
from test_files import fn,entry,OPEN,SOURCE,BYTE,RBYTE
from source_fixture import pin

def cases():
    # Covers both layouts for an array op, including a static offset of zero.
    yield "static","array",fn(1,"main",[],"integer",[
          "const a value:array<integer,3>.of(11,14,11)",
          "return array.get(a,0)+array.get(a,1)+array.length(a)"]),"28"
    yield "dynamic","array",fn(1,"main",[],"option<integer>",[
          "return array.at(array<integer,3>.of(11,14,11),1)"]),"있음(14)"
    yield "to-list","array",fn(1,"main",[],"list<integer>",[
          "return array.to_list(array<integer,3>.of(11,14,11))"]),"[11, 14, 11]"
    yield "from-list","array",fn(1,"main",[],"option<array<integer,2>>",[
          "return array<integer,2>.from_list([3,6])"]),"있음(배열[3, 6])"
    source=fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,
            "대조 값:file.byte_at(r,-1)\n@-1 경우 패턴:실패(why)\n@-1-1 return ok(file.os_code(why))"
            "\n@-2 경우 패턴:성공(v)\n@-2-1 return ok(option<integer>.none())"])+entry(BYTE)
    yield "file","file.os_code",source,"성공(성공(없음))"
    errors=func(1,"badtext","result<integer,text>",['return err("원인")'])
    group=func(3,"branch","result<integer,task.start_error>",[
              "const x value:propagate(task.start(badtext()))","return ok(9)"])
    start="const g value:propagate(task.scope(branch()))"
    for op,result in [("child_failed","참"),("cancelled","거짓")]:
        indicator=("대조 값:task.wait(g)\n@-1 경우 패턴:실패(작업중단(s))\n@-1-1 return ok(task."+op+"(s))"
                   "\n@-2 경우 패턴:실패(실행실패(e))\n@-2-1 return ok(false)\n@-3 경우 패턴:성공(v)\n@-3-1 return ok(false)")
        src=errors+group+func(4,"main","result<boolean,task.start_error>",[start,indicator])
        yield op,"task."+op,src,"성공("+result+")"
    for op,kind,query,fallback,result in [
        ("reason","option<task_reason<text>>","task.reason<text>(c)","option<task_reason<text>>.none()", '있음(실행실패("원인"))'),
        ("issue_id","integer","task.issue_id(c)","0","2"),
        ("is_cleanup","boolean","task.is_cleanup(c)","참","거짓")]:
        picker=(f"5 function lookup\n5-1 input found type:{ISSUES}\n5-2 output {kind}\n"
            "5-3 대조 값:found\n5-3-1 경우 패턴:없음\n5-3-1-1 return "+fallback+
            "\n5-3-2 경우 패턴:있음(items)\n5-3-2-1 대조 값:list.at(items,1)\n"
            "5-3-2-1-1 경우 패턴:없음\n5-3-2-1-1-1 return "+fallback+
            "\n5-3-2-1-2 경우 패턴:있음(c)\n5-3-2-1-2-1 return "+query+"\n")
        src=errors+group+picker+func(4,"main",f"result<{kind},task.start_error>",
                 [start,handle_wait("g","ok(lookup(found:task.issues(g)))")])
        yield op,"task."+op,src,"성공("+result+")"

def run(w):
    data={};covered=set()
    file=w/"한 바이트";file.write_bytes(b"Z")
    for name,op,src,expected in cases():
        f=w/(name+".omni");f.write_bytes(pin(src,name,1,True).encode())
        before=w/(name+"1.obc");now=w/(name+"2.obc")
        checked(BEFORE,"build",f,before)
        st=stats(EXE,f,now)
        assert before.read_bytes()==now.read_bytes()
        d=decode(now.read_bytes());assert d["counts"][op]>0
        assert sum(d["counts"].values())==st["instructionRows"]
        opts=["--read-file",file]if name=="file"else []
        for tool,mode,image in [(BEFORE,"run",now),(EXE,"run",before),(EXE,"go",f)]:
            out=checked(tool,mode,image,*opts).stdout.decode().strip()
            assert out==expected,(name,out,expected)
        data[name]=dict(source=digest(f),image=digest(now),operation=op,counts=d["counts"],value=expected)
        covered.add(op)
    assert set(get("coverage")["missing"])==covered
    assert set(OPS)==set(get("coverage")["corpus"])|covered
    return dict(binary=digest(EXE),extra=sorted(covered),cases=data)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("runtime",r)
    print("PASS",len(r["cases"]),r["extra"])

"""Cross-check the language, not just the bootstrap recipe."""
from test_assembly import (ROOT,OUT,PRE,PV,SOURCE,TOOL,STRESS,SEED,PROBE,Path,tempfile,get,save,run,
                             wire,digest,json,sys,sha256,subprocess,fold_cmd,tools)
from test_bytecode import seal,body,NUMBER,RETURN,END
from test_number_reader import pin
from random import Random
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import ctypes
from ctypes import wintypes

def primitives(w):
    src=w/"글자.omni";pkg=w/"글자.ons";bin=w/"글자.obc"
    src.write_bytes(pin("""1 function decode
1-1 input bytes type:list<integer>
1-2 output result<text,text>
1-3 return 글자(text).from_utf8(바이트에서)(bytes)
2 함수 결합
2-1 입력 조각들 종류:목록<글자>
2-2 출력 글자
2-3 반환 text.합치기(조각들)
3 함수 join
3-1 입력 합치기 종류:글자
3-2 출력 글자
3-3 반환 합치기
4 함수 주함수
4-1 출력 결과<글자,글자>
4-2 상수 처음 값:전파(글자.바이트에서([234,176,128]))
4-3 상수 더함 값:글자.합치기([처음,"😀",join("test")])
4-4 조건 값:글자.바이트길이(더함)!=11 또는 글자.바이트읽기(더함,2)!=있음(128)
4-4-1 참일때
4-4-1-1 반환 실패("유실")
4-4-2 거짓일때
4-5 반환 성공(더함)
""","self-assembly",1,True).encode())
    run(TOOL,"pack",pkg,src);run(TOOL,"build",pkg,bin)
    assert bin.read_bytes()[8:10]==b"\x13\x12"
    second=w/"again.obc";run(SEED,"build",pkg,second)
    assert second.read_bytes()==bin.read_bytes()
    for ex,cmd,target in ((TOOL,"run",bin),(SEED,"run",pkg),(SEED,"run",src),(SEED,"run-ir",src),(STRESS,"run",bin)):
        assert run(ex,cmd,target).decode().strip()=='성공("가😀test")'
    for ex in (PV/TOOL.name,PRE/"build/omnis.exe"):
        run(ex,"run",bin,code=2,error="E_OBC")
    rng=Random(571830)
    values=[[],[0],[-1],[256],[10**100],[-10**100],[128],[192,128],[193,129],[237,160,128],[244,144,128,128],
            [240,128,128,128],[255],[224,128,128],[244,143,191,191],[226,130],[194,128],[239,187,191]]
    values.extend([[v] for v in range(256)])
    values+=[list(rng.randbytes(rng.randrange(2,21)))for _ in range(44)]
    vals=["","a","한영 mix","가","가","🚲👩‍💻","\t\"\\\r\n","저장 \u0300","ＡＢＣ","🫖","1/0","𐀀"]
    strings=[[],*[[s]for s in vals]]+[[rng.choice(vals)for i in range(rng.randrange(2,10))]for _ in range(38)]
    values.extend([list("".join(s).encode()) for s in strings])
    def check(item):
        fn,value=item
        if fn=="decode":
            error=None
            if any(v<0 or v>255 for v in value):error="E_BYTE_RANGE"
            elif 0 in value:error="E_TEXT_NUL"
            else:
                try:answer=bytes(value).decode("utf8")
                except UnicodeDecodeError:error="E_UTF8"
        else:
            error=None;answer="".join(value)
        # CLI output uses Omnis string quoting (control bytes other than
        # CR, LF and TAB can be literal). Top-level text is printed unquoted.
        for ex,pg in ((SEED,src),(STRESS,bin),(TOOL,bin)):
            if fn=="decode":
                out=run(ex,"run",pg,fn,"--arg",wire(value)).decode().strip()
                if error:assert out=='실패("'+error+'")',(value,out)
                else:assert out.startswith("성공(") and json.loads(out[3:-1],strict=False)==answer,(value,out)
            else:
                out=run(ex,"run",pg,fn,"--arg",wire(value))
                assert out==answer.encode().replace(b"\n",b"\r\n")+b"\r\n",(value,out)
        return [fn,value,error or "ok"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        cases=list(pool.map(check,[("decode",v) for v in values]+[("결합",s)for s in strings]))
    rejected=[]
    for i,expr in enumerate(['text.join([1])','text.from_utf8(["a"])','text.join(1)','text.from_utf8(2)',
             'text.join(["a"],["b"])','글자.바이트에서()','text.join()','text.from_utf8([1/2])','text.from_utf8([65])']):
        f=w/f'reject{i}.omni'
        f.write_bytes(f"1 function main\n1-1 output integer\n1-2 const x value:{expr}\n1-3 return 1\n".encode())
        for exe in (TOOL,SEED):
            run(exe,"build",f,w/"fail.obc",code=2,error="E_UNHANDLED" if i==8 else "E_")
            assert not (w/"fail.obc").exists()
        rejected.append(expr)
    mutated=[]
    for i,(kind,expr,operator) in enumerate([("글자","text.join([])",b"\x25\x04\x29\x06"),
                                      ("결과<글자,글자>","text.from_utf8([65])",b"\x25\x06\x2a\x07")]):
        f=w/f"op{i}.omni";b=w/f"op{i}.obc"
        f.write_bytes(f"1 함수 주함수\n1-1 출력 {kind}\n1-2 반환 {expr}\n".encode())
        run(TOOL,"build",f,b)
        x=b.read_bytes()[:-64];assert x[8]==19 and x.count(operator)==1
        samples={"missing":x[:8]+x[9:],"repeated":x[:8]+b"\x13"+x[8:],"old":x[:8]+b"\x12"+x[9:],
                 "unneededByteRead":x[:9]+b"\x12"+x[9:]}
        for k,value in [(0,0x26),(1,1),(2,43),(2,42-i),(3,4)]:
            samples[f"type-{k}-{value}"]=x.replace(operator,operator[:k]+bytes([value])+operator[k+1:])
        if not i:
            basic=body(NUMBER,RETURN,END)
            samples["unneededBuild"]=basic[:8]+b"\x13"+basic[8:]
        for label,raw in samples.items():
            bad=w/"mutant.obc";bad.write_bytes(seal(raw))
            for ex in (SEED,TOOL):run(ex,"run",bad,code=2,error="E_OBC")
            mutated.append([i,label])
    return dict(toolSha256=tools(),cases=cases,totals=dict(Counter(k for _,_,k in cases)),
                rejected=rejected,mutants=mutated,old=2,image=digest(bin),revision=json.loads(pkg.read_bytes())["revision"])

def streams(w):
    first=OUT/"첫조립.obc";full=OUT/"조립.obc"
    paths=[w/(str(i)+" 대상.txt")for i in range(64)]
    for f in paths:f.write_bytes(b"")
    checks={}
    def fold(label,sources,*,exe=TOOL,reason=None,fail=None):
        out=w/(label+".txt")
        c=fold_cmd(exe,first,"첫","첫",sources,out)
        if fail:
            run(*c,code=2,error=fail);assert not out.exists()
            checks[label]=fail;return
        rec=json.loads(run(*c,code=int(bool(reason))))
        if reason:
            assert rec["error"]==reason and rec["phase"]=="step" and not out.exists()
        else:
            expected=b"\n".join(f.read_bytes()for f in sources)
            assert expected==out.read_bytes() and rec["sha256"]==digest(out)
            assert rec["files"]==len(sources) and rec["bytesWritten"]==len(expected)
            assert rec["chunks"]==sum(max(1,(f.stat().st_size+511)//512) for f in sources)
        checks[label]=rec
    fold("empty",paths[:1]);fold("64",paths)
    fold("65",paths+[paths[0]],fail="E_ARGUMENT")
    for i,n in enumerate([1,2,3,510,511,512,513,1023,1024,1025]):
        paths[i].write_bytes(b"X"*n+"🫖한글\r\n".encode())
    fold("split",paths[:11]);fold("splitStress",paths[3:5],exe=STRESS)
    fold("repeat",[paths[2],paths[2]])
    fold("missing",paths[:2]+[w/"missing.txt"],fail="E_FILE_GRANT")
    fold("dir",[w],fail="E_FILE_GRANT")
    paths[10].write_bytes(b"x\x00y")
    fold("NUL",paths[:11],reason="E_TEXT_NUL")
    paths[10].write_bytes(b"\xf0\x9f");paths[11].write_bytes(b"\x8d\xb5")
    fold("broken",paths[9:12],reason="E_UTF8")
    assert checks["broken"]["file"]==2
    for i,target in enumerate([paths[4],paths[0]]):
        b=target.read_bytes()
        run(*fold_cmd(TOOL,first,"첫","첫",paths[:2],target),code=2,error="E_IO")
        assert target.read_bytes()==b
        checks["existing"+str(i)]="E_IO"
    bad=w/"bad.txt"
    run(*fold_cmd(TOOL,first,"첫","첫",[],bad),code=2,error="E_ARGUMENT")
    run(TOOL,"fold-files",first,"첫시작","첫누적","첫완료","--read-file",paths[0],code=2,error="E_ARGUMENT")
    run(*fold_cmd(TOOL,full,"첫","조립",paths[:1],bad),code=2,error="E_FOLD_TYPE")
    assert not bad.exists()
    checks.update(noInput="E_ARGUMENT",noTarget="E_ARGUMENT",badType="E_FOLD_TYPE")
    fixture=w/"part.omni"
    def change(name,source,answer,phase="step",copies=1):
        fixture.write_bytes(source)
        cmd=fold_cmd(TOOL,full,"검사기","조립",[fixture]*copies,bad)
        r=json.loads(run(*cmd,code=1))
        assert r["error"]==answer and r["phase"]==phase and not bad.exists(),(name,r)
        checks[name]=r
    for name,s,reason in [("emptySource",b"","E_STAGE_SOURCE"),("tooLarge",b"100 function main\n","E_STAGE_RANGE"),
                           ("orphan",b"1-2 return 3\n","E_PATH"),("duplicate",b"1 function x\n1 function y","E_PATH"),
                           ("invalid",b"1 function x\xff","E_UTF8")]:
        change(name,s,reason)
    change("missingLast",b"1 function x\n","E_STAGE_COUNT","finish")
    change("extra",b"1 function x\n","E_STAGE_COUNT",copies=29)
    # This line begins like a root in the old regex but belongs to an expression.
    inner="  2-2 return (\n1 - 4\n)\r\n2 function demo\n2-1 output integer\n"
    fixture.write_bytes(inner.encode())
    merged=w/"full.omni"
    cmd=fold_cmd(TOOL,full,"검사기","조립",[fixture]*28,merged)
    r=json.loads(run(*cmd))
    def shifted(o):
        if not o:return inner
        return inner.replace("2-2 return",f"{o}02-2 return").replace("2 function",f"{o}02 function").replace("2-1 output",f"{o}02-1 output")
    assert merged.read_bytes()=="\n".join(map(shifted,[1]*4+[0,0,5]+[6]*19+[0,0])).encode()
    checks["nested"]=r
    bom=b"\xef\xbb\xbf"
    fixture.write_bytes(bom+inner.encode())
    target=w/"bom.omni"
    rec=json.loads(run(*cmd[:-1],target))
    assert target.read_bytes()==merged.read_bytes() and rec["sha256"]==r["sha256"]
    checks["bomNested"]=rec
    blocks=[bom,bom+b"X"+bom,bom+bom+b"Y",b"A"*512+bom,b"Z"+bom]
    for dest,block in zip(paths,blocks):dest.write_bytes(block)
    target=w/"bom.txt"
    rec=json.loads(run(*fold_cmd(TOOL,first,"첫","첫",paths[:len(blocks)],target)))
    assert target.read_bytes()==b"\n".join(block.removeprefix(bom)for block in blocks)
    checks["bomFirstOnly"]=rec
    return checks

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        w=Path(temp)
        answers=primitives(w)
        print("PASS text",len(answers["cases"]),len(answers["mutants"]),flush=True)
        results=streams(w)
        print("PASS files",len(results))
    rec=dict(text=answers,files=results)
    if "--record" in sys.argv:save("text",rec)
    assert rec==get("text")

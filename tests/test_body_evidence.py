"""Check feature witnesses from the actual OBC bytes, without consulting compiler reports."""
from test_requirements import (ROOT,OUT,EXE,BEFORE,OLD_BUILD,get,save,digest,json,checked,
                               tempfile,sys,Path,base,patch,rules,view)
from test_instruction_runtime import cases
from test_layout_trace import example
from decode_instructions import decode,OPS,SYMBOLS
from source_fixture import pin
from collections import Counter
import re
FAMILIES="""machine option observation result list record task task_reason task.start_error task.stop_reason
task.issue file.source file.reader file.error file.receiver channel.receive_end channel.send_end
channel.error file.chunk array""".split()
KEYS=("bits","fixed","tasks","scope","listReplace","arrays","textRead","textBuild")
def reference(data):
    rows={}
    decoded=decode(data,body_trace=rows)
    first={};seen=set();level=0;lookup={};scope_origin=None
    def scope(n,site):
        nonlocal level,scope_origin
        if n>level:scope_origin=site;level=n
    for t,k,code,item in rows["types"]:
        lookup[t]=k
        descriptor=dict(type=t,family=FAMILIES[k])
        inner=lookup.get(item,0)
        seen.add(("type",k,code,inner))
        if inner:descriptor["itemFamily"]=FAMILIES[inner]
        if k==0:
            if code<128:
                descriptor.update(width=code//2+1,signed=bool(code%2))
                first.setdefault("fixed",descriptor)
            else:
                descriptor["width"]=code-127
                first.setdefault("bits",descriptor)
        if k==19:first.setdefault("arrays",descriptor)
        if 6<=k<=18:first.setdefault("tasks",descriptor)
        if k in (15,16):scope(6 if inner==5 else 5,descriptor)
        scope({10:1,11:3,12:3,13:3,14:4,17:5,18:7}.get(k,0),descriptor)
    for fn,pc,op,symbol,line,origin in rows["commands"]:
        descriptor=dict(slot=fn,pc=pc,operation=op,instructionLine=line,**origin)
        if symbol:descriptor["operator"]=symbol
        seen.add(("inst",op,symbol))
        if op=="list.replace":first.setdefault("listReplace",descriptor)
        if op in ("text.replace","text.take_until") or symbol in ("join","from_utf8","from_number","exact_decimal"):
            first.setdefault("textBuild",descriptor)
        if symbol in ("byte_at","byte_length","find_any"):first.setdefault("textRead",descriptor)
        if op.startswith("file.")or op=="channel":scope(3,descriptor)
        elif op in ("task.cleanup","task.is_cleanup"):scope(2,descriptor)
        elif op in ("task.scope","task.issues","task.reason","task.issue_id","task.child_failed"):scope(1,descriptor)
    if level:first["scope"]=scope_origin
    return dict(bodyFacts=len(seen),reasons=first,scope=level),decoded,rows

def panel(p,stats=None):
    before=p.read_bytes()
    wanted,parsed,rows=reference(before)
    actual=json.loads(checked(EXE,"profile",p,"--why").stdout)
    assert p.read_bytes()==before
    assert actual==dict(rules.report(p),**wanted),(p,actual,wanted)
    for key in KEYS:
        assert bool(actual[key])==(key in wanted["reasons"])
    assert actual["prefixBytes"]+8==parsed["headerBytes"]
    assert json.loads(checked(EXE,"profile",p,"--why").stdout)==actual
    if stats:
        assert stats["bodyFacts"]==wanted["bodyFacts"] and stats["bodyReader"]=="omnis"
    return dict(report=actual,types=len(rows["types"]),instructions=len(rows["commands"])),parsed

def additional():
    for name,kind,expr in (
        ("join","글자",'text.join(["A","B"])'),
        ("decode","결과<글자,글자>","text.from_utf8([97])"),
        ("read","정수",'text.byte_length("옴니스")'),
        ("at","선택<정수>",'text.byte_at("옴니스",0)'),
        ("both","정수",'text.byte_length(text.join(["한","글"]))'),
        ("twice","정수",'text.byte_length("secret-constant")+text.byte_length("another")'),
        ("all","정수",'text.byte_length(text.join(["가","나"]))')):
        extra=('1-2 상수 one 값:0b000\n1-3 상수 two 값:signed<8>.of(-1)\n'
               '1-4 상수 three 값:array<integer,2>.of(1,2)\n1-5 상수 four 값:목록.교체([7,8],2,9)\n')if name=="all"else""
        yield "texts/"+name,f"1 함수 main\n1-1 출력 {kind}\n"+extra+("1-6"if extra else"1-2")+" 반환 "+expr
    for name,op,source,result in cases():yield "runtime/"+name,source

def mutable(w):
    code=(EXE.parent/"contracts.omni").read_text("utf8")
    src=w/"checker.omni";unpublished=w/"must-not-exist.obc";faults={}
    paths=dict(bits=view.SAMPLE,task=ROOT/"examples/tasks/게임입력전달.omni",
               list=ROOT/"src/tools/정수한칸.omni",arrays=ROOT/"examples/collections/세칸배열.omni",
               file=ROOT/"examples/files/읽기인계.omni",simple=rules.SINGLE,both=w/"both.omni",all=w/"all.omni")
    for i,(label,which,a,b,expected) in enumerate([
        ("missing","bits","954 함수 요구기능","954 함수 잘못된기능","E_NAME"),
        ("shape","bits","951-1 칸 fixedAt","951-1 칸 otherAt","E_BIND_PROFILE"),
        ("bits","bits","bitsAt:bitsAt","bitsAt:0","E_OBC"),
        ("not-first","bits","bitsAt:bitsAt","bitsAt:bitsAt+1","E_OBC"),
        ("fixed","task","fixedAt:fixedAt","fixedAt:0","E_OBC"),
        ("tasks","task","tasksAt:tasksAt","tasksAt:0","E_OBC"),
        ("stage","file","scope:scope,scopeAt","scope:3,scopeAt","E_OBC"),
        ("stageAt","file","scopeAt:scopeAt","scopeAt:0","E_OBC"),
        ("replace","list","replaceAt:replaceAt","replaceAt:0","E_OBC"),
        ("arrays","arrays","arrayAt:arrayAt","arrayAt:0","E_OBC"),
        ("textRead","both","readAt:readAt","readAt:0","E_OBC"),
        ("textBuild","both","buildAt:buildAt","buildAt:0","E_OBC"),
        ("swapped","both","buildAt:buildAt","buildAt:readAt","E_OBC"),
        ("added","simple","replaceAt:replaceAt","replaceAt:1","E_OBC"),
        ("range","bits","bitsAt:bitsAt","bitsAt:999999","E_BIND_PROFILE"),
        ("negative","bits","bitsAt:bitsAt","bitsAt:-1","E_BIND_PROFILE")]):
        image=w/f"checker{i}.obc"
        assert code.count(a)==1,(a,code.count(a))
        changed=code.replace(a,b)
        if label=="shape":changed=changed.replace("fixedAt:fixedAt","otherAt:fixedAt")
        src.write_bytes(changed.encode())
        checked(ROOT/"build/omnis.exe","build",src,image)
        p=checked(EXE,"build",paths[which],unpublished,"--checker",image,fail=expected)
        assert not p.stdout and not unpublished.exists()and not list(w.glob("*.omnis-*"))
        faults[label]=dict(checker=digest(image),error=expected)
    previous=w/"prior-checker.obc"
    r=json.loads(checked(EXE,"build",paths["all"],previous,"--using",OLD_BUILD.parent,"--stats").stdout)
    assert r["profileReader"]=="omnis"and r["bodyReader"]=="legacy"and not r["bodyFacts"]
    assert digest(previous)==digest(w/"texts-all.obc")
    return dict(invalid=faults,legacy=digest(previous))

def run(w):
    results={};counter=Counter();shapes=set()
    def observe(key,p,stats=None):
        r,d=panel(p,stats)
        assert "secret-constant"not in json.dumps(r)
        results[key]=r
        counter.update(d["counts"])
        shapes.add(r["report"]["scope"])
    def build(key,src,opts=()):
        p=w/(key.replace("/","-")+".obc")
        old=p.with_suffix(".prior.obc")
        checked(BEFORE,"build",src,old,*opts)
        info=json.loads(checked(EXE,"build",src,p,*opts,"--stats").stdout)
        assert p.read_bytes()==old.read_bytes()
        observe(key,p,info)
        return p
    with patch.multiple(rules,EXE=EXE,READER=EXE.parent/"profile.obc"):
        for k in get("wire")["programs"]:
            p=build(k,ROOT/k)
            assert digest(p)==get("corpus")["observations"]["byteIdentical"][k]["sha256"]
        for k in ("contracts","profile","generator"):observe(k,EXE.parent/(k+".obc"))
        for k,text in additional():
            src=w/(k.split("/")[-1]+".omni")
            src.write_bytes(pin(text,k,1,True).encode())
            build(k,src)
        for k,src in (("bits",view.SAMPLE),("list",ROOT/"src/tools/정수한칸.omni"),("simple",rules.SINGLE)):
            build(k,src)
        source,*args=example()
        build("linked",source,args)
        for args in (("--why","--why"),("--summary",),("--why","1-1")):
            checked(EXE,"profile",w/"bits.obc",*args,fail="E_ARGUMENT")
        content=(w/"bits.obc").read_bytes()
        p=w/"invalid.obc"
        from hashlib import sha256
        for damaged in (content[0:8]+b"\x01"+content[11:-64],content[:-65],content[:-64]+b"\x00"):
            p.write_bytes(damaged+sha256(damaged).hexdigest().encode())
            assert not checked(EXE,"profile",p,"--why",fail="E_OBC").stdout
    assert set(counter)==set(OPS)
    assert {k for item in results.values()for k in item["report"]["reasons"]}==set(KEYS)
    return dict(binary=digest(EXE),before=digest(BEFORE),cases=results,opcodes=dict(counter),
                stages=sorted(shapes),custom=mutable(w))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    print("PASS",len(r["cases"]),r["stages"],len(r["custom"]["invalid"]))
    save("evidence",r)

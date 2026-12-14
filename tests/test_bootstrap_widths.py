"""Compare the live, optional width checker with exact results and the seed."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import statistics
import tempfile
import time

from test_bootstrap_bind import rebuild
from test_bootstrap_calls import diagnostic, packaged
from test_bootstrap_expr import EXE, ROOT, corpus, digest, prepare, run, run_examples
from build_expr import BIND_LINKER, FLOW_SOURCE, checked_locals, compile_program, prepare_binder
from operator_owners import catalog, query
import test_bits
import test_fixed
from test_rv64 import independent, program, segment
from test_clock import iv

PAD=ROOT/"examples/circuits/패드방향.omni"
OUT=ROOT/"output/bootstrap-widths-0.23"


def outputs(path):
    rows=[]
    for signal,start in ((242,0),(242,4),(242,5),(242,7),(128,4),(0,0),(119,4)):
        raw=(signal>>start)&15
        n=raw-16 if raw>=8 else raw
        want=f"성공({n})" if start<=4 else '실패("E_RANGE")'
        args=["방향읽기","--arg",f"0b{signal:08b}","--arg",str(start)]
        assert run([EXE,"run",path,*args]).decode().strip()==want
        rows.append([signal,start,want])
    assert run([EXE,"run",path]).decode().strip()=="성공(-1)"
    return rows


def focused(work,binder,build,out):
    package=packaged(work,PAD.read_text(encoding="utf8"),"pad-axis")
    proofs={}
    for src in (PAD,package):
        old=work/(src.suffix[1:]+"-seed.obc")
        new=work/(src.suffix[1:]+"-own.obc")
        run([EXE,"build",src,old])
        receipt=build(src,new)
        assert old.read_bytes()==new.read_bytes()
        values=outputs(src)
        assert outputs(new)==values
        for signal,start,want in values:
            assert run([EXE,"sim-circuit",src,"방향읽기",f"0b{signal:08b}",f"0b{start:03b}"]).decode().strip()==want
        view=checked_locals(src,binder,widths=True)
        assert {r["op"] for r in view["operators"]}=={"slice","reinterpret","concat","of"}
        sliced,=checked_locals(src,binder,widths=True,op="잘라내기")["operators"]
        assert sliced["type"]=="result<bits<4>,text>"
        assert [r["type"] for r in sliced["operands"]]==["bits<8>","unsigned<3>"]
        proofs[src.suffix]={"sha256":digest(new),"bytes":new.stat().st_size,"values":values,
                            "contracts":receipt["localContracts"],"view":view}
    # Source spelling is discarded for derivable bit widths by the canonical package.
    other=work/"explicit"
    other.mkdir()
    explicit=packaged(other,PAD.read_text(encoding="utf8").replace("비트열.이어붙이기","비트열<8>.이어붙이기"),"pad-axis")
    assert package.read_bytes()==explicit.read_bytes()
    menu=catalog(package,compiler=binder,widths=True)
    numbered=catalog(package,compiler=binder,widths=True,numbered=True)
    assert numbered["window"]==menu["window"] and "menu" not in numbered
    assert numbered["entries"]==[[i,*r] for i,r in enumerate(menu["menu"])]
    entry=menu["menu"].index(["reinterpret",["bits<4>"],"signed<4>",1])
    draft=work/"candidate.ons"
    picked=catalog(package,entry=entry,window=menu["window"],rename="가로방향",destination=draft,compiler=binder,widths=True)
    assert picked["status"]=="renamed"
    assert query(package,"재해석",["bits<4>"],"signed<4>",compiler=binder,widths=True)["matches"]==picked["matches"]
    before,after=(json.loads(p.read_bytes()) for p in (package,draft))
    uid=picked["matches"][0]["function"]["id"]
    for n in before["nodes"]:
        if n["id"]==uid:
            assert n["attributes"]["name"]=="방향읽기"
            n["attributes"]["name"]="가로방향"
    assert before["nodes"]==after["nodes"]
    for f in (draft,work/"draft.obc"):
        if f!=draft: build(draft,f)
        assert run([EXE,"run",f]).decode().strip()=="성공(-1)"
        assert run([EXE,"run",f,"가로방향","--arg","0b11110010","--arg","5"]).decode().strip()=='실패("E_RANGE")'
    assert catalog(draft,window=menu["window"],entry=entry,compiler=binder,widths=True)["status"]=="stale"
    duplicated=packaged(work,PAD.read_text(encoding="utf8")+
                        "\n4 함수 세로읽기\n4-1 입력 값 종류:비트열<4>\n4-2 출력 부호정수<4>\n"
                        "4-3 반환 부호정수<4>.재해석(값)\n","two-axes")
    withheld=work/"ambiguous.ons"
    ambiguous=query(duplicated,"재해석",["bits<4>"],"signed<4>",rename="축읽기",
                    destination=withheld,compiler=binder,widths=True)
    assert ambiguous["status"]=="ambiguous" and len(ambiguous["matches"])==2 and not withheld.exists()
    named=catalog(duplicated,compiler=binder,widths=True,owners=True,numbered=True)
    slot,=(i for i,op,ins,t,n in named["entries"] if (op,ins,t,n)==("reinterpret",["bits<4>"],"signed<4>",2))
    assert named["names"][slot]==sorted(["방향읽기","세로읽기"])
    plain=packaged(work,program("1+2"),"plain")
    old_menu=catalog(plain)
    new_menu=catalog(plain,compiler=binder,widths=True)
    assert old_menu["menu"]==new_menu["menu"] and old_menu["window"]!=new_menu["window"]
    assert catalog(plain,entry=0,window=old_menu["window"],compiler=binder,widths=True)["status"]=="stale"
    (out/"패드원본.ons").write_bytes(package.read_bytes())
    (out/"패드후보.ons").write_bytes(draft.read_bytes())
    old_kernel=ROOT/"output/bootstrap-operators-0.23/연산검사기.obc"
    assert checked_locals(PAD,old_kernel,operators=True)["operators"]==[]
    diagnostic([BIND_LINKER,"--width-contracts","--sites",PAD,old_kernel],"E_NAME")
    # Mutate both shared inference predicates. The real compiler must observe the changes.
    path=work/"deny.omni"; mutant=path.with_suffix(".obc")
    original=(work/"폭검사기.omni").read_text(encoding="utf8")
    law='14-5-1-1 반환 n>=0 그리고 n<2^target.extent'
    assert original.count(law)==1
    path.write_text(original.replace(law,'14-5-1-1 반환 거짓'),encoding="utf8")
    run([EXE,"build",path,mutant])
    diagnostic([BIND_LINKER,"--width-contracts","--sites",PAD,mutant],"E_RANGE")
    join_rule='17-13-1-3 반환 형식번호(pool:pool,shape:형식(family:"bits",first:0,second:0,owner:0,extent:width))'
    assert original.count(join_rule)==1
    bit_mutant=work/"no-join.omni"; bit_image=bit_mutant.with_suffix(".obc")
    bit_mutant.write_text(original.replace(join_rule,"17-13-1-3 반환 invalid"),encoding="utf8")
    run([EXE,"build",bit_mutant,bit_image])
    diagnostic([BIND_LINKER,"--width-contracts","--sites",PAD,bit_image],"E_TYPE")
    return {"artifacts":proofs,"edit":picked,"menu":menu,"explicitEqualsImplicitPackage":True,
            "otherProfileRejected":True,"duplicateOwners":ambiguous,"sharedLiteralRuleMutationRejected":True,
            "sharedJoinMutationRejected":True}


TABLE="""
4 function verifyTable
4-1 output list<integer>
4-2 var values type:list<integer> value:[]
4-3 var byte type:integer value:0
4-4 loop mode:times count:256
4-4-1 var start type:integer value:0
4-4-2 loop mode:times count:8
4-4-2-1 const reply value:방향읽기(신호:bits<8>.reinterpret(unsigned<8>.wrap(byte)),시작:unsigned<3>.wrap(start))
4-4-2-2 match reply
4-4-2-2-1 case ok(x)
4-4-2-2-1-1 set target:values value:list.append(values,integer.widen(x))
4-4-2-2-2 case err(e)
4-4-2-2-2-1 if (e="E_RANGE")
4-4-2-2-2-1-1 then
4-4-2-2-2-1-1-1 set target:values value:list.append(values,16)
4-4-2-2-2-1-2 else
4-4-2-2-2-1-2-1 set target:values value:list.append(values,17)
4-4-2-3 set target:start value:start+1
4-4-3 set target:byte value:byte+1
4-5 return values
"""
TESTBENCH="""
module tb;
reg [7:0] data;
reg [2:0] offset;
wire failed;
wire [3:0] value;
omnis dut(data,offset,failed,value);
integer byte_value,start;
initial begin
  for(byte_value=0;byte_value<256;byte_value=byte_value+1)
    for(start=0;start<8;start=start+1) begin
      data=byte_value; offset=start; #1;
      $display("%d %d %b %b",byte_value,start,failed,value);
    end
end
endmodule
"""


def hardware(work,build,out):
    reference=work/"seed.v"; hdl=work/"direction.v"
    run([EXE,"build-circuit",PAD,"방향읽기",reference])
    receipt=build(PAD,hdl,circuit="방향읽기")
    assert hdl.read_bytes()==reference.read_bytes()
    assert run([EXE,"verify-circuit",PAD,"방향읽기",hdl]).strip()==b"OK"
    pkg=packaged(work,PAD.read_text(encoding="utf8"),"pad-axis")
    from_package=work/"from-package.v"
    build(pkg,from_package,circuit="방향읽기")
    assert from_package.read_bytes()==hdl.read_bytes()
    from test_bootstrap_calls import LIB, LOCK, START
    controller=ROOT/"examples/circuits/한자리덧셈.omni"
    adder=work/"adder.v"; build(controller,adder,circuit="한자리덧셈")
    assert run([EXE,"verify-circuit",controller,"한자리덧셈",adder]).strip()==b"OK"
    library_src=ROOT/"examples/circuits/조작패드.omni"
    library=packaged(work,library_src.read_text(encoding="utf8"),"pad-library")
    lock=work/"controller.lock"; run([EXE,"lock",lock,library,"패드","허브"])
    client=work/"입력.omni"
    client.write_text("1 함수 읽기\n1-1 입력 값 종류:비트열<8>\n1-2 입력 칸 종류:무부호정수<3>\n"
                      "1-3 출력 결과<비트열<2>,글자>\n1-4 반환 허브::선택신호(신호:값,시작:칸)\n",encoding="utf8")
    device=work/"import.v"; build(client,device,circuit="읽기",lock=lock,libraries=[library])
    assert run([EXE,"verify-circuit",library_src,"패드::선택신호",device]).strip()==b"OK"
    wrong=work/"unusable.v"
    try:
        build(START,wrong,circuit="주함수",lock=LOCK,libraries=[LIB])
    except ValueError as exc:
        assert "E_NET_TYPE" in str(exc) or "E_NET_OP" in str(exc),str(exc)
    else:
        raise AssertionError("unbounded integer hardware interface")
    assert not wrong.exists()
    expected=[]
    for byte in range(256):
        for start in range(8):
            raw=(byte>>start)&15
            expected.append(16 if start>4 else raw-16 if raw>=8 else raw)
    driver=work/"table.omni"
    driver.write_text(PAD.read_text(encoding="utf8")+TABLE,encoding="utf8")
    image=work/"table.obc"; build(driver,image)
    mixed=work/"mixed.v"; build(driver,mixed,circuit="방향읽기")
    assert mixed.read_bytes()==hdl.read_bytes()
    assert json.loads(run([EXE,"run",image,"verifyTable"]))==expected
    (work/"tb.v").write_text(TESTBENCH,encoding="ascii")
    iv(work,"iverilog",["-B","-g2005","-s","tb","-o","dir.vvp","direction.v","tb.v"])
    observed=[]
    results=iv(work,"vvp",["-M","dir.vvp"])
    for row in results.splitlines():
        byte,start,fail,value=row.split()
        assert int(byte)*8+int(start)==len(observed) and fail in ("0","1")
        raw=int(value,2)
        if fail=="1": assert raw==0
        observed.append(16 if fail=="1" else raw-16 if raw>=8 else raw)
    assert observed==expected
    (out/"패드방향.v").write_bytes(hdl.read_bytes())
    return {"inputs":len(expected),"valid":len(expected)-expected.count(16),"rangeFailures":expected.count(16),
            "hdlSha256":digest(hdl),"tableImageSha256":digest(image),"sourceAndPackageEqual":True,
            "seedVerilogEqual":True,"isolatedEntryFromMixedProgram":True,"unsupportedInterfaceRejected":True,
            "receipt":receipt,"adderSha256":digest(adder),"lockedLibraryCircuitSha256":digest(device),
            "simulationTableSha256":sha256(results.encode()).hexdigest()}


def native(work,build,out):
    text=PAD.read_text(encoding="utf8")
    entry="4 function outside\n4-1 output result<signed<4>,text>\n4-2 return 방향읽기(신호:0b11110010,시작:5)\n"
    source=work/"two-entries.omni"
    source.write_text(text+"\n"+entry,encoding="utf8")
    package=packaged(work,source.read_text(encoding="utf8"),"rv-pad")
    cases=[]
    for label,src,fn,want in (("pad",PAD,"","성공(-1)"),("other",source,"outside",'실패("E_RANGE")'),
                               ("package",package,"","성공(-1)"),
                               ("wrap",ROOT/"examples/numbers/한칸.omni","순환예제","0"),
                               ("saturate",ROOT/"examples/numbers/한칸.omni","포화예제","255")):
        ref=work/(label+"-reference.elf"); elf=work/(label+".elf"); flat=elf.with_suffix(".bin")
        run([EXE,"build-rv64",src,ref,*([fn] if fn else [])])
        receipt=build(src,elf,rv64=fn)
        build(src,flat,rv64=fn)
        assert elf.read_bytes()==ref.read_bytes() and segment(elf)==flat.read_bytes()
        assert independent(segment(elf))[0]==want
        assert run([EXE,"run-rv64",elf]).decode().strip()==want
        assert run([EXE,"run",src,*([fn] if fn else [])]).decode().strip()==want
        cases.append({"case":label,"value":want,"elfSha256":digest(elf),"binSha256":digest(flat),"build":receipt})
        if label=="pad":
            (out/"패드방향.elf").write_bytes(elf.read_bytes())
            (out/"패드방향.bin").write_bytes(flat.read_bytes())
    failures={}
    for src,fn,extension,expected in ((PAD,"방향읽기",".elf","E_ENTRY"),(PAD,"",".txt","E_RV_FILE"),
                                      (ROOT/"examples/numbers/조명눈금.omni","",".elf","E_RV_TYPE")):
        dest=work/("unsupported"+extension)
        try: build(src,dest,rv64=fn)
        except ValueError as exc:
            assert expected in str(exc),str(exc)
            failures[expected]=True
        else: raise AssertionError("unrepresentable native entry")
        assert not dest.exists()
    library_src=ROOT/"examples/circuits/조작패드.omni"
    library=packaged(work,library_src.read_text(encoding="utf8"),"rv-library")
    lock=work/"pad.lock"
    run([EXE,"lock",lock,library,"패드","허브"])
    client=work/"게임.omni"
    client.write_text("1 함수 주함수\n1-1 출력 결과<비트열<2>,글자>\n"
                      "1-2 반환 허브::선택신호(신호:0b11110010,시작:0)\n",encoding="utf8")
    elf=work/"linked.elf"
    build(client,elf,rv64="",lock=lock,libraries=[library])
    assert independent(segment(elf))[0]==run([EXE,"run-rv64",elf]).decode().strip()=="성공(0b10)"
    return {"programs":cases,"rejections":failures,"lockedLibrary":{"elfSha256":digest(elf),"result":"성공(0b10)"}}


def boundary_errors(work,binder):
    # Names and type failures on opposite operands check diagnostic ordering.
    cases=[("bits.concat(0b"+"0"*64+",0b1)","E_WIDTH"),
           ("bits<64>.concat(0b"+"0"*64+",0b1)","E_TYPE"),
           ("bits.slice(true,0)","E_WIDTH"),("bits.slice(ghost,0)","E_NAME"),
           ("bits.reinterpret(1)","E_WIDTH"),("bits<4>.reinterpret(0b1111)","E_TYPE"),
           ("signed<4>.reinterpret(0b111)","E_TYPE"),("bits.bit_xor(0b11,0b1)","E_TYPE"),
           ("bits<3>.slice(0b01,0)","E_TYPE"),("bits.shift_left(0b10,0b1)","E_TYPE"),
           ("integer.widen(2)","E_TYPE"),("unsigned<8>.checked(true)","E_TYPE"),
           ("unsigned<8>.of(4+0)","E_TYPE"),("unsigned<8>.wrap_add(true,ghost)","E_TYPE"),
           ("unsigned<8>.wrap_add(256,ghost)","E_RANGE"),
           ("unsigned<64>.of(18446744073709551616)","E_RANGE"),
           ("unsigned<64>.of(340282366920938463463374607431768211457)","E_RANGE")]
    for w in range(1,65):
        for signed in (False,True):
            lo,hi=test_fixed.limits(w,signed)
            for n in (lo-1,hi+1):
                cases.append((f"{test_fixed.ty(w,signed)}.of({n})","E_RANGE"))
    def reject(case):
        i,(expr,code)=case
        f=work/f"invalid-{i}.omni"
        f.write_text(program(expr),encoding="utf8")
        answer=diagnostic([EXE,"check",f],code)
        assert diagnostic([BIND_LINKER,"--width-contracts","--sites",f,binder],code)==answer
        return [expr,answer.replace(str(f),f.name)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(reject,enumerate(cases)))


def matrix(work,binder,build):
    # Source programs with expected results computed by Python integer arithmetic.
    # The full checking path sees every generated expression. Narrow and broad
    # profiles must yield identical lowering sites, including source positions.
    baseline=prepare_binder(work/"old",None,EXE,operators=True)
    def one(item):
        label,(source,predicates)=item
        f=work/(label+".omni")
        f.write_text(source,encoding="utf8")
        run([EXE,"check",f])
        sites=run([BIND_LINKER,"--width-contracts","--sites",f,binder])
        assert sites==run([BIND_LINKER,"--operator-contracts","--sites",f,baseline])
        return label,{"sourceSha256":digest(f),"predicates":predicates,"sites":len(sites.splitlines())}
    def programs():
        for w in range(1,65):
            yield f"bits-{w}",test_bits.matrix(w)
            for signed in (False,True):
                yield f"{'signed' if signed else 'unsigned'}-{w}",test_fixed.matrix(w,signed)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=dict(pool.map(one,programs()))
    # End-to-end images exercise every width in a normal build and in the VM.
    images=[]
    for first in range(1,65,8):
        lines=[]
        for i,w in enumerate(range(first,first+8),1):
            typ=f"signed<{w}>"
            pattern="0b"+"1"*w
            lines.extend([f"{i} function check{i}",f"{i}-1 output boolean",
                          f"{i}-2 const raw value:bits<{w}>.reinterpret({typ}.of(-1))",
                          f"{i}-3 return (raw={pattern}) and (integer.widen({typ}.reinterpret(raw))=-1)"])
        lines.extend(["9 function main","9-1 output boolean","9-2 return "+" and ".join(f"check{i}()" for i in range(1,9))])
        src=work/f"roundtrip-{first}.omni"; src.write_text("\n".join(lines),encoding="utf8")
        seed=src.with_suffix(".seed.obc"); new=src.with_suffix(".obc")
        run([EXE,"build",src,seed]); stats=build(src,new)
        assert seed.read_bytes()==new.read_bytes() and run([EXE,"run",new]).decode().strip()=="참"
        images.append({"widths":[first,first+7],"sha256":digest(new),"contracts":stats["localContracts"]})
    return {"programs":rows,"predicates":sum(r["predicates"] for r in rows.values()),
            "roundtripImages":images,"rejections":boundary_errors(work,binder)}


def timing(work,expr,flow,binder):
    old=prepare_binder(work/"old",None,EXE,operators=True)
    samples={k:[] for k in ("seed","operators","widths")}
    for i in range(7):
        hashes=set()
        order=list(samples)
        for k in order[i%3:]+order[:i%3]:
            dest=work/f"{k}-{i}.obc"
            start=time.perf_counter()
            if k=="seed": run([EXE,"build",PAD,dest])
            else: compile_program(PAD,dest,compiler=expr,flow_compiler=flow,binding_compiler=binder if k=="widths" else old,
                                  operators=True,widths=k=="widths")
            samples[k].append(round(1000*(time.perf_counter()-start),3))
            hashes.add(digest(dest))
        assert len(hashes)==1
    targets={}
    for target,extension,command,entry in (("circuit","v","build-circuit","방향읽기"),("rv64","elf","build-rv64","")):
        values={"seed":[],"widths":[]}
        for i in range(7):
            hashes=set()
            for k in (("widths","seed") if i%2 else ("seed","widths")):
                dest=work/f"{k}-{i}.{extension}"
                start=time.perf_counter()
                if k=="seed":
                    run([EXE,command,PAD,*([entry] if entry else []),dest])
                else:
                    compile_program(PAD,dest,compiler=expr,flow_compiler=flow,binding_compiler=binder,
                                    widths=True,**{target:entry})
                values[k].append(round(1000*(time.perf_counter()-start),3))
                hashes.add(digest(dest))
            assert len(hashes)==1
        targets[target]={"samplesMs":values,"medianMs":{k:statistics.median(v) for k,v in values.items()}}
    return {"samplesMs":samples,"medianMs":{k:statistics.median(v) for k,v in samples.items()},"targets":targets}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("focused","matrix","self","corpus","examples","hardware","native","time"))
    parser.add_argument("--out",type=Path,default=OUT)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder); (work/"old").mkdir()
        binder=prepare_binder(work,None,EXE,widths=True)
        expr=prepare(work); flow=work/"flow.obc"
        run([EXE,"build",FLOW_SOURCE,flow])
        build=partial(compile_program,compiler=expr,flow_compiler=flow,binding_compiler=binder,widths=True)
        if args.suite=="focused": result=focused(work,binder,build,args.out)
        elif args.suite=="hardware": result=hardware(work,build,args.out)
        elif args.suite=="native": result=native(work,build,args.out)
        elif args.suite=="matrix": result=matrix(work,binder,build)
        elif args.suite=="self":
            result=rebuild(work,expr,flow,binder,args.out,contract_source=work/"폭검사기.omni",widths=True,
                           game_source=PAD,verify_game=outputs)
        elif args.suite=="corpus": result=corpus(work,expr,EXE,build)
        elif args.suite=="examples": result=run_examples(work,expr,args.out,build)
        else: result=timing(work,expr,flow,binder)
        result.update(seedSha256=digest(EXE),checkerSha256=digest(binder),linkerSha256=digest(BIND_LINKER),
                      vmSha256=digest(BIND_LINKER.with_name("omnis-local-vm.dll")))
    (args.out/(args.suite+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",args.suite)


if __name__=="__main__":
    main()

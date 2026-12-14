"""Check actual Omnis expression trees against canonical ONS and the seed's source sites."""
import argparse
from collections import Counter
from hashlib import sha256
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from source_fixture import pin
from test_source_lexer import seed_document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from source_bindings import BRIDGE, facts, inspect as bindings
from source_expression import EXE, inspect, parse_file, parser_source, reference_facts


def run(args):
    p = subprocess.run(args,capture_output=True,timeout=120)
    assert p.returncode==0,(args,p.stderr.decode("utf8","replace"))
    return p.stdout


def parenthesize(tree):
    """Generate source from the chosen child edges, then let a separate compiler read it."""
    tokens = tree["tokens"]
    texts = []
    for i,n in enumerate(tree["nodes"],1):
        assert 1 <= n["first"] <= n["mark"] <= n["last"] <= len(tokens)
        assert all(0 < k < i for k in n["children"])
        c = [texts[k-1] for k in n["children"]]
        kind = n["kind"]
        if kind == "binary":
            source = f"({c[0]} {n['op']} {c[1]})"
        elif kind == "unary":
            source = f"({n['op']} {c[0]})"
        elif kind == "group":
            source = "("+c[0]+")"
        elif kind == "list":
            source = "["+",".join(c)+"]"
        elif kind == "call":
            source = c[0]+"("+",".join(c[1:])+")"
        elif kind == "argument":
            source = c[0]+":"+c[1]
        elif kind == "index":
            source = "("+c[0]+"["+c[1]+"])"
        elif kind == "field":
            source = "("+c[0]+"."+c[1]+")"
        else:
            assert kind in {"number","bits","string","name","boolean","logic","member","label","builtin",
                            "type","type-name","size"},kind
            source = " ".join(t["raw"] for t in tokens[n["first"]-1:n["last"]])
        texts.append(source)
    return texts[tree["root"]-1]


def canonical_trials(work,exe,image):
    body = work/"expr"
    exprs = [f"2 {a} 3 {b} 2" for a,b in itertools.product(("+","-","*","/","^"),repeat=2)
             if b!="^" or a!="/"]
    exprs += ["-2^2","2^-2","2^3^2","(-2)^2","8-3-2","9%4*2","(2+3)*4","---2",
              "1<2 그리고(and) 3<=4","(true 또는 false) 그리고(true)","not(아님) false(거짓)",
              '0b10_01','"한글\\n원문"','[1,2+3,4]','[1,2][1]','목록.조회([3,5],2)',
              "list.length(list.append([4],5))","list.replace([7],1,8)",
              "R(x:1).x+M::bonus()","묶음.복사(R(x:1),x:2).x","Mix(right:2,left:4)",
              "Mix(left:Mix(left:1,right:2),right:R(x:3).x)", "0.00004e+9",
              "무부호정수<8>.순환더하기(255,1)", "bits<8>.reinterpret(unsigned<8>.of(21))",
              "array<integer,2>.of(2,3)", 'list<option<integer>>.of(some(3))',
              'array<list<integer>,2>.of([1],[2])']
    helpers = ("1 record R\n1-1 field x type:integer\n2 function bonus module:M visibility:package\n"
               "2-1 output integer\n2-2 return 3\n3 function Mix\n3-1 input left type:integer\n"
               "3-2 input right type:integer\n3-3 output integer\n3-4 return left-right\n")
    packed = []
    variants = []
    for expr in exprs:
        body.write_bytes(expr.encode())
        actual = parse_file(image,body,exe=exe)
        assert actual["status"]=="parsed",(expr,actual)
        variants.append(parenthesize(actual))
    for name,srcs in (("original",exprs),("grouped",variants)):
        program = helpers
        for i,value in enumerate(srcs,4):
            program += f"{i} function f{i}\n{i}-1 output integer\n{i}-2 const x value:{value}\n{i}-3 return 1\n"
        path=work/(name+".omni")
        path.write_bytes(pin(program,"expression-roundtrip",0,True).encode())
        package = path.with_suffix(".ons")
        run([exe,"pack",package,path])
        packed.append(package.read_bytes())
    assert packed[0]==packed[1],"the parser's child edges changed the canonical ONS"
    return {"expressions":len(exprs),"packageBytes":len(packed[0]),"packageSha256":sha256(packed[0]).hexdigest()}


def negative_trials(work,exe,image):
    body,source = work/"expr",work/"bad.omni"
    cases = ["2+","a b","(2","1,2","a.","f(,1)","f(1,)","[1,]","a[]","(1,2)","[1)","x.y()",
             "a<b<c","true 그리고 false 또는 true","true or false and true","a::","a::b","(f)(1)",
             "list.at([1])","list.length([1],2)","list.at(a:1,b:2)","묶음.복사(x:1)",
             'f@"bad"()', 'a.x@"00000000-0000-1000-8000-000000000000"', "0b2", "0b1__1","0b_0",
             "0b"+"1"*65,"("*129+"1"+")"*129,"unsigned<0>.of(3)","bits<65>.slice(0b1,1)",
             "array<integer,01>.of(1)","array<integer,1048577>.of()","result<integer>.ok(2)","file.chunk_at(1)"]
    for expr in cases:
        body.write_bytes(expr.encode())
        actual = parse_file(image,body,exe=exe)
        source.write_bytes(("1 function main\n1-1 output integer\n1-2 return "+expr+"\n").encode())
        base = subprocess.run([BRIDGE,"--syntax",source],capture_output=True)
        assert base.returncode and actual["status"]=="error",(expr,actual,base.stderr)
        assert actual["code"]!="E_EXPR_PROFILE",(expr,actual)
        if "byteOffset" in actual:
            assert 0 <= actual["byteOffset"] <= len(expr.encode())
    valid = ("("*128+"1"+")"*128,"2^"+"-2","(true or false) and true","true or (false and false)",
             "list.조회(at)([1],1)","f(f)",'true::f()',"`그리고`","[]","f()",
             'result<integer,text>.err("원인")',"option<integer>.some(1)","연결.열기<무부호정수<8>>()",
             "bits<3>.slice(0b1010_1100,5)")
    for expr in valid:
        body.write_bytes(expr.encode())
        assert parse_file(image,body,exe=exe)["status"]=="parsed",expr
        source.write_bytes(("1 function main\n1-1 output integer\n1-2 return "+expr+"\n").encode())
        run([BRIDGE,"--syntax",source])
    return {"rejected":len(cases),"accepted":len(valid)}


def precedence_runs(work,exe,image):
    source,expr = work/"powers.omni",work/"power"
    inputs = ["-2^2","(-2)^2","2^3^2"]
    for i,original in enumerate(inputs):
        expr.write_bytes(original.encode())
        tree = parse_file(image,expr,exe=exe)
        inputs[i] = parenthesize(tree)
    source.write_text("1 function main\n1-1 output list<rational>\n1-2 return list<rational>.of("
                      +",".join(inputs)+")\n",encoding="utf8")
    package,program = source.with_suffix(".ons"),source.with_suffix(".obc")
    run([exe,"pack",package,source])
    run([exe,"build",package,program])
    for path in (source,package,program):
        assert run([exe,"run",path]).strip()==b"[-4, 4, 512]",path
    return {"grouped":inputs,"outputs":[-4,4,512],"paths":["omni","ons","obc"]}


def statement_trials(work,exe,image):
    body = work/"statement"
    uid = "A3E11CA1-9959-4BEC-AB90-42D8F8A055C2"
    for text in (f'const @id:"{uid}" value:f(value:2) type:integer name:x',
                 f'상수 이름:x 종류:정수 값:f(value:2) @id:"{uid}"'):
        body.write_bytes(text.encode())
        tree = parse_file(image,body,statement=True,exe=exe)
        assert tree["status"]=="parsed" and parenthesize(tree)=="f(value:2)",tree
    body.write_bytes(f'return array<list<integer>,3>.of([X@"{uid}"],[2],[3])'.encode())
    tree = parse_file(image,body,statement=True,exe=exe)
    def child(n,k):
        return tree["nodes"][n["children"][k]-1]
    root = tree["nodes"][tree["root"]-1]
    array = child(child(root,0),0)
    assert array["op"]=="array" and child(array,0)["op"]=="list" and child(child(array,0),0)["op"]=="integer"
    assert child(array,1)["kind"]=="size" and tree["tokens"][child(array,1)["mark"]-1]["raw"]=="3"
    use, = reference_facts(tree,42)
    assert use[8]==uid.lower() and use[7]=="X" and tree["tokens"][child(child(root,1),0)["idToken"]-1]["raw"]=='"'+uid+'"'
    for text,code in (("loop mode:forever","E_NO_EXPRESSION"),("const x value:1 value:2","E_FIELD"),
                      ('return 1 @id:"bad"',"E_ID"),("function hello","E_EXPR_PROFILE")):
        body.write_bytes(text.encode())
        assert parse_file(image,body,statement=True,exe=exe)["code"]==code
    body.write_bytes("가.".encode())
    bad = parse_file(image,body,exe=exe)
    assert bad["status"]=="error" and 0<=bad["byteOffset"]<=len(body.read_bytes())
    return {"reordered":2,"nestedType":True,"pinnedReference":True,"specificDiagnostics":4}


def corpus(work,exe,image):
    documents = sorted((ROOT/"examples").rglob("*.omni"))
    own_source = work/"reader.omni"
    documents += [ROOT/"tests/binding_shapes.omni",ROOT/"output/source-binding-0.23/점수원문.omni",own_source]
    reports = {}
    body = work/"row"
    for document in documents:
        key = "bootstrap/parser-and-lexer" if document==own_source else document.relative_to(ROOT).as_posix()
        group = [document]
        if document.parent == ROOT/"examples/modules":
            group.extend(p for p in document.parent.glob("*.omni") if p!=document)
        if subprocess.run([BRIDGE,"--syntax",*group],capture_output=True).returncode:
            assert key=="examples/imports/시작.omni",("unexpected unsupported seed input",key)
            reports[key] = {"unsupportedSeedInput":True}
            continue
        rows,_ = seed_document(document)
        data = facts(group)
        foreign = {r[3]:r[1] for r in data if r[0]=="node" and r[2]==0}
        counts = Counter()
        pending = []
        raw = document.read_bytes()
        for row in rows:
            if row["kind"] not in ("return","if","call","match","const","var","set","loop"):
                continue
            body.write_bytes(raw[row["begin"]:row["end"]])
            tree = parse_file(image,body,statement=True,offset=row["begin"],line=row["line"],exe=exe)
            if tree.get("code")=="E_NO_EXPRESSION" and row["kind"]=="loop":
                assert any(t["value"] in ("forever","계속") for t in row["tokens"])
                counts["withoutExpression"] += 1
                continue
            if tree["status"]=="error" and tree["code"]=="E_EXPR_PROFILE":
                pending.append(row["label"])
                continue
            assert tree["status"]=="parsed",(document,row["label"],tree)
            number = foreign[row["label"]]
            expected = [r for r in data if r[0] in ("use","derive") and r[1]==number
                        and not (r[0]=="use" and r[6]=="write")]
            actual = reference_facts(tree,number,first_site=int(row["kind"]=="set"))
            assert actual==expected,(document,row["label"],actual,expected)
            for t in tree["tokens"]:
                assert raw[t["begin"]:t["end"]].decode()==t["raw"]
            counts["parsed"] += 1
            counts["references"] += sum(r[0]=="use" for r in actual)
        assert not pending,(key,pending)
        reports[key] = {**counts,"outsideProfile":pending}
    return reports


def integration(work):
    source = ROOT/"output/source-binding-0.23/점수원문.omni"
    full,code = bindings([source],"2-3",expression_reader=True)
    assert (full,code)==bindings([source],"2-3") and code==0
    def without_sites(paths,*,oracle=False):
        rows = facts(paths,oracle=oracle)
        selected = next(r[1] for r in rows if r[0]=="node" and r[2]==0 and r[3]=="2-3")
        return [r for r in rows if not (r[0] in ("use","derive") and r[1]==selected)]
    with patch("source_bindings.facts",side_effect=without_sites):
        assert bindings([source],"2-3",expression_reader=True)==(full,code)
    target, = [r["declaration"]["id"] for r in full["bindings"] if r["role"]=="call"]
    package = ROOT/"examples/modules/점수.ons"
    snapshot = json.loads(package.read_bytes())
    dest = work/"홈보너스.ons"
    run([EXE,"patch",package,snapshot["revision"],dest,target,"name","홈보너스"])
    after = json.loads(dest.read_bytes())
    before_nodes, after_nodes = ({n["id"]:n for n in p["nodes"]} for p in (snapshot,after))
    assert before_nodes.keys()==after_nodes.keys() and [k for k in before_nodes if before_nodes[k]!=after_nodes[k]]==[target]
    assert run([EXE,"run",dest]).strip()==run([EXE,"run",package]).strip()==b"[12, 30]"
    assert bindings([source],"2-3",expected="0"*64,expression_reader=True)[0]["status"]=="stale"
    assert inspect(source,"999")[0]["status"]=="missing"
    assert inspect(source,"2-3",expected="0"*64)[0]["status"]=="stale"
    foreign,code = inspect(ROOT/"examples/imports/시작.omni","1-3")
    assert code==0 and [(s[7],s[9]) for s in reference_facts(foreign,1)]==[("계산","리그"),("선수",None)]
    return {"edited":target,"preservedIds":len(after_nodes),"output":[12,30]}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("exe",nargs="?",type=Path,default=EXE)
    p.add_argument("--out",type=Path)
    p.add_argument("--quick",action="store_true")
    args=p.parse_args()
    exe=args.exe.resolve()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder)
        src,image=work/"reader.omni",work/"reader.obc"
        src.write_bytes(parser_source())
        run([exe,"build",src,image])
        result={"runtime":sha256(exe.read_bytes()).hexdigest(),"parserSource":sha256(src.read_bytes()).hexdigest(),
                "canonical":canonical_trials(work,exe,image),"syntaxChecks":negative_trials(work,exe,image),
                "powers":precedence_runs(work,exe,image),"statements":statement_trials(work,exe,image),
                "integration":integration(work)}
        if not args.quick:
            result["corpus"]=corpus(work,exe,image)
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            args.out.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
        print("PASS",result["canonical"],result["syntaxChecks"],"documents",len(result.get("corpus",{})))


if __name__=="__main__":
    main()

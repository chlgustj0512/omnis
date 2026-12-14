"""Replay the same fully specified bit-operation rename through three existing tools."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import tempfile

from benchmark import Counts, measure
from compare import wire
from operator_owners import EXE, ROOT, catalog, checked_locals, query, run
from build_expr import BIND_LINKER, prepare_binder
from source_fixture import pin


PAD = ROOT / "examples/circuits/패드방향.omni"
SIGNATURE = {"op":"reinterpret","inputs":["bits<4>"],"result":"signed<4>"}
NAME = "가로방향"
ARMS = ("inventory","menu","signature")


def fixture(work, size):
    source = PAD.read_text(encoding="utf8")
    for index in range(4, size+1):
        width = 1 + index % 8
        source += (f"\n{index} function extra{index}\n{index}-1 input n type:integer\n"
                   f"{index}-2 output unsigned<{width}>\n{index}-3 return unsigned<{width}>.wrap(n)\n")
    original = work / "input.omni"
    package = work / "input.ons"
    original.write_text(pin(source, f"width-cost-{size}", 1, True), encoding="utf8")
    run([EXE,"pack",package,original])
    return package, source


def checked_runners(package, artifact, build_tool):
    run([build_tool,"build",package,artifact])
    return ((EXE,package),(build_tool,artifact))


def apply_and_verify(package, dest, kernel, base, mode, build_tool=EXE):
    revision = base["revision"]
    uid, = (n["id"] for n in base["nodes"] if n["attributes"].get("name")=="방향읽기")
    events = [{"request":{"task":"rename unique owner","revision":revision,**SIGNATURE,"name":NAME}}]
    if mode == "inventory":
        rows = checked_locals(package,kernel,widths=True)
        events.append({"request":{"tool":"operators","widths":True},"response":rows})
        owner, = {r["function"]["id"] for r in rows["operators"] if r["op"]==SIGNATURE["op"]
                  and [v["type"] for v in r["operands"]]==SIGNATURE["inputs"] and r["type"]==SIGNATURE["result"]}
        edit = {"tool":"patch","revision":rows["revision"],"id":owner,"field":"name","value":NAME}
        updated = run([EXE,"patch",package,edit["revision"],dest,owner,"name",NAME]).decode().strip()
        response = {"revision":updated}
    elif mode == "menu":
        view = catalog(package,compiler=kernel,widths=True)
        events.append({"request":{"tool":"catalog","widths":True},"response":view})
        entry = view["menu"].index([SIGNATURE["op"],SIGNATURE["inputs"],SIGNATURE["result"],1])
        edit = {"tool":"catalog","widths":True,"entry":entry,"window":view["window"],"rename":NAME}
        response = catalog(package,entry=entry,window=view["window"],rename=NAME,
                           destination=dest,compiler=kernel,widths=True)
    else:
        edit = {"tool":"query","widths":True,"revision":revision,**SIGNATURE,"rename":NAME}
        response = query(package,**SIGNATURE,revision=revision,rename=NAME,destination=dest,
                         compiler=kernel,widths=True)
    events.append({"request":edit,"response":response})
    candidate = json.loads(dest.read_bytes())
    expected = [{**n,"attributes":{**n["attributes"],"name":NAME}} if n["id"]==uid else n for n in base["nodes"]]
    assert candidate["nodes"]==expected
    assert response.get("candidateRevision",response["revision"])==candidate["revision"]
    artifact = dest.with_suffix(".obc")
    for runner,path in checked_runners(dest,artifact,build_tool):
        caller = run([runner,"run",path]).decode().strip()
        rejected = run([runner,"run",path,NAME,"--arg","0b11110010","--arg","5"]).decode().strip()
        assert (caller,rejected)==("성공(-1)",'실패("E_RANGE")')
    events.append({"request":{"tool":"verify","revision":candidate["revision"]},"response":{
        "changed":[uid],"caller":caller,"outOfRange":rejected,"bytecodeSha256":sha256(artifact.read_bytes()).hexdigest()}})
    return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"output/bootstrap-widths-0.23/ai")
    parser.add_argument("--build-tool",type=Path,default=EXE,help="후보를 컴파일하고 실행할 검증 도구")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    count = Counts()
    result = {}
    logs = {}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        root = Path(tmp)
        kernel = prepare_binder(root,None,EXE,widths=True)
        for size in (3,24,97):
            folder = root/str(size)
            folder.mkdir()
            package, source = fixture(folder,size)
            base = json.loads(package.read_bytes())
            candidate_hashes = set()
            arms = {}
            for mode in ARMS:
                dest = folder/(mode+".ons")
                events, cost = measure(lambda:apply_and_verify(package,dest,kernel,base,mode,args.build_tool))
                candidate_hashes.add(sha256(dest.read_bytes()).hexdigest())
                logs[f"{size}/{mode}"] = events
                arms[mode] = {"wire":count(wire(events)),"change":count(wire(events[-2]["request"])),
                              "resource":cost,"verified":True,"modelCalls":0}
            assert len(candidate_hashes)==1
            result[size] = {"sourceTokens":count(source),"candidateSha256":candidate_hashes.pop(),"arms":arms}
    evidence = {"cases":result,"seedSha256":sha256(EXE.read_bytes()).hexdigest(),
                "buildToolSha256":sha256(args.build_tool.read_bytes()).hexdigest(),
                "linkerSha256":sha256(BIND_LINKER.read_bytes()).hexdigest(),
                "protocol":"Local tool adapter with a typed request already supplied. Includes all caller-visible queries, replies, edit, and verification. No model inference or natural-language search."}
    for name, data in (("cost",evidence),("exchanges",logs)):
        (args.out/(name+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS 9 deterministic rename and execution checks")


if __name__=="__main__":
    main()

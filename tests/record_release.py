"""Freeze verified local artifacts only after the final executable passes."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")
gc_base = ROOT / "output/seed-0.14-2026-12-06"
previous = ROOT / "output/seed-0.21-2026-12-07"
destination = ROOT / "output/seed-0.22-2026-12-08"
exe = ROOT / "build/omnis.exe"
debug = ROOT / "build/omnis-debug.exe"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


reports = {}
version = subprocess.check_output([str(exe),"--version"],text=True).strip()
assert version == "omnis seed 0.22.0"
for name in ("test-report.json", "test-report-debug.json", "fuzz-report.json", "analysis-report.json", "pe-report.json",
             "omnis-identity.json", "omnis-debug-identity.json", "omnis-package.json", "omnis-debug-package.json",
             "omnis-variants.json", "omnis-debug-variants.json", "omnis-collections.json", "omnis-debug-collections.json",
             "omnis-records.json", "omnis-debug-records.json", "omnis-dependencies.json", "omnis-debug-dependencies.json",
             "omnis-structure.json", "omnis-debug-structure.json","omnis-core-ir.json","omnis-debug-core-ir.json",
             "omnis-bytecode.json", "omnis-debug-bytecode.json", "omnis-tree-edit.json","omnis-debug-tree-edit.json",
             "omnis-projection.json","omnis-debug-projection.json","omnis-modules.json","omnis-debug-modules.json",
             "omnis-imports.json","omnis-debug-imports.json",
             "omnis-memory.json","omnis-debug-memory.json","omnis-gc-stress-memory.json","memory.json",
             "omnis-rv64.json","omnis-debug-rv64.json",
             "omnis-fixed.json","omnis-debug-fixed.json","omnis-gc-stress-fixed.json",
             "omnis-bits.json","omnis-debug-bits.json","omnis-gc-stress-bits.json",
             "omnis-circuits.json","omnis-debug-circuits.json","omnis-clock.json","omnis-debug-clock.json","omnis-tasks.json","omnis-debug-tasks.json","omnis-gc-stress-tasks.json","task-costs.json",
             "omnis-scopes.json","omnis-debug-scopes.json","omnis-gc-stress-scopes.json"):
    reports[name] = json.loads((ROOT / "build" / name).read_text(encoding="utf-8-sig"))
for name in ("test-report.json", "fuzz-report.json"):
    assert reports[name]["passed"] and reports[name]["sha256"] == sha(exe), name
assert reports["test-report-debug.json"]["passed"]
assert reports["test-report-debug.json"]["sha256"] == sha(debug)
for binary in [exe,debug]:
    for suite in ("identity", "package", "variants", "collections", "records", "dependencies", "structure",
                  "core-ir", "bytecode","tree-edit","projection","modules","imports","circuits","clock","tasks"):
        result = reports[f"{binary.stem}-{suite}.json"]
        assert result["passed"] and result["executable_sha256"] == sha(binary)
analysis = reports["analysis-report.json"]
stress=ROOT/"build/omnis-gc-stress.exe"
for binary in (exe,debug,stress):
    info=reports[binary.stem+"-memory.json"]
    assert info["passed"] and info["methods"]>=15 and info["skipped"]==int(binary==stress)
    assert info["executable_sha256"]==sha(binary)
gc=reports["memory.json"]
assert gc["previous_manifest"]==sha(gc_base/"manifest.json") and gc["repeats"]==9
baseline=json.loads((gc_base/"manifest.json").read_bytes())
for name,oldsha in [("omnis.exe",baseline["executable"]["sha256"]),
                    ("omnis-bench-core.exe",baseline["measurement"]["bench_sha256"])]:
    assert gc["sha256"][name]==dict(new=sha(ROOT/"build"/name),old=oldsha)
for label,want in [("copies-2000","1"),("copies-256","1"),("lookup","있음(2)"),("counter","60000")]:
    case=gc["cases"][label]
    if label=="copies-2000":
        assert case["image"]==sha(gc_base/"pressure14.obc") and case["source"]==sha(gc_base/"pressure14.omni")
    for mode in ("tree","core","saved"):
        for kind in ("new","old"):
            data=case["modes"][mode][kind]
            if kind=="old" and label=="copies-2000":
                assert data==dict(result="E_RESOURCE",samples=[])
                continue
            assert data["result"]==want and len(data["samples"])==gc["repeats"]
            for sample in data["samples"]:
                assert sample["value"]==want
                if kind=="new":
                    assert (sample["gc_cycles"]>0)==label.startswith("copies")
                    assert sample["gc_eval_peak"]>=sample["arena_eval"]
assert {unit["unit"] for unit in analysis} == {"main", "number"}
for unit in analysis:
    assert unit["exit"] == 0 and unit["warnings"] == 0
    for name, digest in unit["inputs"].items():
        assert digest == sha(ROOT / "src/seed" / name), name
assert reports["pe-report.json"]["sha256"] == sha(exe)
assert not reports["pe-report.json"]["python_or_node_import"]
measurement = ROOT / "build/representation-and-core.json"
oracle = json.loads(measurement.read_text(encoding="utf-8"))
assert oracle["release_sha256"] == sha(exe)
assert oracle["bench_sha256"] == sha(ROOT/"build/omnis-bench-core.exe")
assert oracle["repeats"] >= 9
before = previous / "representation-and-core.json"
old = json.loads(before.read_bytes())
assert sha(before)==json.loads((previous/"manifest.json").read_bytes())["measurement"]["sha256"]
numbers = ROOT/"build/numbers.json"
arithmetic = json.loads(numbers.read_bytes())
assert arithmetic["verified"]["cases"] == 6720 and arithmetic["verified"]["cutoffs"] == 5825
numeric_base=previous/"numbers.json"
assert sha(numeric_base)==json.loads((previous/"manifest.json").read_bytes())["arithmetic"]["sha256"]
for k,d in json.loads(numeric_base.read_bytes())["sha256"].items():
    if k.startswith("build/baseline11/"):
        assert arithmetic["sha256"][k]==d
assert all(sha(ROOT/p)==v for p,v in arithmetic["sha256"].items())
assert set(arithmetic["paired"])=={"integer","fraction","promote","large"}
for pair in arithmetic["paired"].values():
    assert set(pair["samples"])=={"base","current"}
    assert all(len(v)==15 for v in pair["samples"].values())
    assert len({s["value"] for rows in pair["samples"].values() for s in rows})==1
projection_keys={lang+"-"+style for lang in ("ko","en","both") for style in ("compact","explicit")}
module_package=ROOT/"examples/modules/점수.ons"
import_lock=ROOT/"examples/imports/점수.lock"
import_source=ROOT/"examples/imports/시작.omni"
assert reports["omnis-imports.json"]["methods"]==reports["omnis-debug-imports.json"]["methods"]>=16
links=oracle["offline_links"]
assert links["baseline_sha256"]==sha(ROOT/"build/omnis-full-link.exe")
for key,value in (("game","12"),("none-dropped","700"),("96-dropped","700")):
    data=links["cases"][key]
    if key=="none-dropped": assert len(set(data["image_sha256"].values()))==1
    else: assert data["image_bytes"]["compact"]<data["image_bytes"]["full"]
    for mode in ("compact","full"):
        samples=data["samples"][mode]
        assert len(samples)==oracle["repeats"] and all(s["value"]==value for s in samples)
game=links["cases"]["game"]
assert game["lock_sha256"]==sha(import_lock) and game["source_sha256"]==sha(import_source)
assert game["package_sha256"]==sha(module_package)
modules=oracle["module_views"]
assert modules["game"]["roundtrip_package_sha256"]==sha(module_package)
assert reports["omnis-modules.json"]["methods"]==reports["omnis-debug-modules.json"]["methods"]>=14
for key,expected in (("game","[12, 30]"),("64-modules","2016")):
    views=modules[key]
    for field in ("sizes","image_sha256","roundtrip_package_sha256"):
        assert views[field]==old["module_views"][key][field]
    assert set(views["sizes"])==set(views["samples"])==projection_keys
    for samples in views["samples"].values():
        assert len(samples)==oracle["repeats"] and all(s["value"]==expected for s in samples)
for current,initial in zip(oracle["cases"],old["cases"],strict=True):
    assert current["case"]==initial["case"]
    views=current["native_views"]
    assert set(views["sizes"])==set(views["samples"])==projection_keys
    assert views["sizes"]==initial["native_views"]["sizes"]
    assert views["image_sha256"]==initial["native_views"]["image_sha256"]
    assert views["roundtrip_package_sha256"]==current["ons_sha256"]
    for samples in views["samples"].values():
        assert len(samples)==oracle["repeats"] and all(s["value"]==current["value"] for s in samples)
for case, baseline in zip(oracle["cases"], old["cases"], strict=True):
    for key in ("case", "entry", "value", "ons_sha256", "sizes"):
        assert case[key] == baseline[key]
    assert case["bytecode"]["sha256"] == baseline["bytecode"]["sha256"]
    assert all(len(v)==oracle["repeats"] for v in case["bytecode"]["elapsed_samples"].values())
    for group in ("tree", "core", "full_core", "saved"):
        samples = case["timing_samples"][group]
        assert len(samples) == oracle["repeats"] and all(s["value"] == case["value"] for s in samples)
for test in ("test-report.json", "test-report-debug.json"):
    assert reports[test]["ir_comparisons"] == sum(r["compared_ir"] for r in reports[test]["results"]) > 0
    assert sum(reports[test]["obc_comparisons"].values()) == reports[test]["ir_comparisons"]
assert oracle["checked_native_dependency_views"] == len(oracle["cases"]) == 11
assert len({case["case"] for case in oracle["cases"]}) == len(oracle["cases"])
large = next(c for c in oracle["cases"] if c["case"] == "97-functions")
assert all(s["lowered_functions"]==3 for s in large["timing_samples"]["core"])
assert all(s["lowered_functions"]==97 for s in large["timing_samples"]["full_core"])
assert all(len(v)==oracle["repeats"] for v in large["revision_series"]["elapsed_ms"].values())

environment = os.environ.copy()
environment["PATH"] = ""
native = subprocess.run([str(exe), "run", str(ROOT / "examples/01-혼용-더하기.omni")],
                        env=environment, capture_output=True, timeout=10)
assert native.returncode == 0 and native.stdout.strip() == b"5" and not native.stderr
example = ROOT / "examples/package/점수.ons"
packaged = subprocess.run([exe, "run", example], env=environment, capture_output=True, timeout=10)
assert packaged.returncode == 0 and packaged.stdout.strip() == b"5" and not packaged.stderr

def native_text(*args):
    return subprocess.check_output([exe,*args], env=environment, timeout=10).decode("utf-8").strip()

assert native_text("run-ir",example) == "5"
series = [json.loads(line) for line in native_text("run-revisions","주함수",example,example).splitlines()]
assert [(r["value"],r["lowered"],r["reused"]) for r in series] == [("5",2,0),("5",0,2)]

player_impact = json.loads(native_text("impact",ROOT/"examples/records/선수.omni","1-2"))
assert [n["path"] for n in player_impact["directUses"]] == ["2-2","2-3","3-2","4-2","5-2","5-3","5-4"]
assert {n["name"] for n in player_impact["affectedRoots"]} == {"선수","주함수","누구","별명확인","득점전후"}
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
    local=[]
    for p in (import_lock,import_source,module_package):
        target=Path(folder)/p.name
        target.write_bytes(p.read_bytes())
        local.append(target)
    linked=Path(folder)/"리그.obc"
    native_text("link",linked,*local)
    native_text("verify-link",linked,*local)
    assert native_text("imports",linked).encode()==import_lock.read_bytes()
    for p in local: p.unlink()
    assert native_text("run",linked)=="12"
    linked_image=linked.read_bytes()
    assert linked_image==(previous/"리그.obc").read_bytes()
    modular=Path(folder)/"경기.ons"
    modular.write_bytes(module_package.read_bytes())
    image=modular.with_suffix(".obc")
    native_text("build",modular,image)
    modular.unlink()
    assert native_text("run",image)=="[12, 30]"
    module_image=image.read_bytes()
    assert module_image==(previous/"경기.obc").read_bytes()
    pieces=ROOT/"examples/numbers/일곱조각.omni"
    exact=str(2**64)
    number_image=Path(folder)/"일곱조각.obc"
    native_text("build",pieces,number_image)
    for mode,path in (("run",pieces),("run-ir",pieces),("run",number_image)):
        assert native_text(mode,path)==exact
    reused=[json.loads(line) for line in native_text("run-revisions","주함수",pieces,pieces).splitlines()]
    assert [(r["value"],r["reused"]) for r in reused]==[(exact,0),(exact,1)]
    source = Path(folder)/"선수.omni"
    source.write_bytes((ROOT/"examples/records/선수.omni").read_bytes())
    image = source.with_suffix(".obc")
    native_text("build",source,image)
    source.unlink()
    native_text("check",image)
    saved_result = native_text("run",image,"득점전후")
    assert saved_result == "[30, 35]"
    player_image = image.read_bytes()
    assert (previous/"선수.obc").read_bytes() == player_image
    assert native_text("run",previous/"선수.obc","득점전후") == saved_result
    score = Path(folder)/"기본.ons"
    native_text("pack",score,ROOT/"examples/edit/점수규칙.omni")
    original=json.loads(score.read_bytes())
    tree_files={score.name:score.read_bytes()}
    tree_example={"기본":native_text("run",score)}
    for label,ops in [("이동",("move","1-4","before","1-3")),
                      ("반복",("wrap","1-3","1-4",ROOT/"examples/edit/두번.fragment"))]:
        target = score.with_name(label+".ons")
        command=("edit",score,original["revision"],target,*ops,"--dense")
        revision = native_text(*command)
        assert native_text(*command)==revision
        record=json.loads(target.read_bytes())
        attributes={n["id"]:n["attributes"] for n in record["nodes"]}
        assert all(attributes[n["id"]]==n["attributes"] for n in original["nodes"])
        tree_files[target.name]=target.read_bytes()
        tree_example[label]=native_text("run",target)
    assert tree_example=={"기본":"30","이동":"25","반복":"70"}
    new = Path(folder)/"수정한점수.ons"
    old_package = json.loads(example.read_bytes())
    entry = next(n for n in old_package["nodes"] if n["attributes"].get("name") == "주함수")
    return_id = entry["children"][-1]["id"]
    args = ("patch",example,old_package["revision"],new,return_id,"값","점수더하기(기존:2,획득:6)")
    new_revision = native_text(*args)
    assert native_text(*args) == new_revision
    updated_package = json.loads(new.read_bytes())
    assert updated_package["revision"] == new_revision
    changed = [a["id"] for a,b in zip(old_package["nodes"],updated_package["nodes"],strict=True) if a != b]
    assert changed == [return_id]
    new_output = native_text("run",new)
    assert new_output == "8" and native_text("run",example) == "5"
    structure_example = {"selected_id":return_id,"base_revision":old_package["revision"],
                         "new_revision":new_revision,"changed_nodes":changed,
                         "original_result":"5","new_result":new_output,"retry_same_revision":True}

def run_entries(source, entries):
    results = {}
    for entry, expected in entries.items():
        run = subprocess.run([exe, "run", ROOT / source, entry], env=environment, capture_output=True, timeout=10)
        assert run.returncode == 0 and not run.stderr, (entry, run.stderr)
        results[entry] = run.stdout.decode("utf-8").strip()
        assert results[entry] == expected, (entry, results[entry])
    return results


contact_results = run_entries("examples/values/연락처.omni", {"등록예제": "내선 204", "주함수": "등록된 연락처 없음",
                             "미확인예제": "전화번호 확인 권한이 없음", "실패예제": "조회 요청 실패"})
score_results = run_entries("examples/collections/점수판.omni", {"주함수": "60", "첫점수": "있음(10)",
                            "빈점수판": "없음", "빈합계": "0"})
players = run_entries("examples/records/선수.omni", {"주함수":"30","누구":"민지","별명확인":"없음","득점전후":"[30, 35]"})

launcher = subprocess.run([os.environ["ComSpec"], "/d", "/c", ".\\첫걸음.cmd --no-pause"],
                          cwd=ROOT, capture_output=True, timeout=15)
launcher_text = launcher.stdout.decode("utf-8", errors="strict").replace("\r\n", "\n")
assert launcher.returncode == 0 and not launcher.stderr
for result in ("\n5\n", "\n참\n", "\n10\n", "\n1267650600228229401496703205376\n", "\n등록된 연락처 없음\n", "\n60\n", "\n[30, 35]\n"):
    assert result in launcher_text

from test_rv64 import independent,segment,digest
rv_source=ROOT/"examples/rv64/연속득점.omni"
rv=reports["omnis-rv64.json"]
assert rv["comparisons"]==json.loads((previous/"omnis-rv64.json").read_bytes())["comparisons"]
machine=reports["omnis-fixed.json"]
assert machine["comparisons"]==json.loads((previous/"omnis-fixed.json").read_bytes())["comparisons"]
from test_bits import matrix as bit_matrix
bits=reports["omnis-bits.json"]
assert bits["comparisons"]==json.loads((previous/"omnis-bits.json").read_bytes())["comparisons"]
circuit=reports["omnis-circuits.json"]
assert circuit["cases"]==json.loads((previous/"omnis-circuits.json").read_bytes())["cases"]
clock=reports["omnis-clock.json"]
assert clock["cases"]==reports["omnis-debug-clock.json"]["cases"]
assert clock["oracle"].startswith("Icarus Verilog version 13")
assert clock["events"]==741==sum(r["samples"] for r in clock["cases"])
assert clock["four_state_input_combinations"]==64 and clock["projections"]==6
assert clock["cases"][0]["transition_proof"] and clock["cases"][0]["negative"]
assert clock["cases"]==json.loads((previous/"omnis-clock.json").read_bytes())["cases"]
task=reports["omnis-tasks.json"]
assert len(task["cases"])==17 and len(task["views"])==6
for binary in (exe,debug,stress):
    report=reports[binary.stem+"-tasks.json"]
    assert report["passed"] and report["executable_sha256"]==sha(binary)
    assert task["cases"]==report["cases"] and task["views"]==report["views"]
assert task["cases"]["capacity"]["trace"][-1]["peak"]==64
assert task["cases"]["reuse"]["trace"][-1]["started"]==75
assert task["cases"]["depth"]["value"]=="성공(실패(작업중단(자원중단)))"
task_costs=reports["task-costs.json"]
assert task_costs["executable_sha256"]==sha(exe) and task_costs["bench_sha256"]==oracle["bench_sha256"]
for c in task_costs["cases"].values():
    assert set(c)=={"sequential","cooperative"}
    assert all(len(v["samples"])==15 for v in c.values())
    assert len({s["value"] for v in c.values() for s in v["samples"]})==1
prior_tasks=json.loads((previous/"omnis-tasks.json").read_bytes())
assert task["cases"]==prior_tasks["cases"] and task["views"]==prior_tasks["views"]
scope=reports["omnis-scopes.json"]
assert len(scope["cases"])==24 and len(scope["views"])==6
for binary in (exe,debug,stress):
    result=reports[binary.stem+"-scopes.json"]
    assert result["passed"] and result["executable_sha256"]==sha(binary)
    assert result["cases"]==scope["cases"] and result["views"]==scope["views"]
assert scope["cases"]["retained-90"]["value"]=="성공(90)" and scope["cases"]["unobserved"]["value"]=="성공(실패(작업중단(하위작업실패)))"
scope_files={}
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
    src=ROOT/"examples/tasks/화면닫기.omni"; pkg=Path(folder)/"화면닫기.ons"; image=pkg.with_suffix(".obc")
    native_text("pack",pkg,src); native_text("build",pkg,image)
    trace=native_text("trace-tasks",image)
    assert [json.loads(line) for line in trace.splitlines()]==scope["cases"]["screen-close"]["trace"]
    assert image.read_bytes()[8]==9 and native_text("run",pkg)==native_text("run",image)==scope["cases"]["screen-close"]["value"]
    scope_files={image.name:image.read_bytes(),pkg.name:pkg.read_bytes(),"화면닫기.trace.jsonl":trace.encode()}
sv=oracle["scope_views"]
assert set(sv["sizes"])==set(sv["samples"])==projection_keys
assert all(len(v)==9 and all(s["value"]==scope["cases"]["screen-close"]["value"] for s in v) for v in sv["samples"].values())
task_files={}
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
    src=ROOT/"examples/tasks/저녁준비.omni"; pkg=Path(folder)/"저녁준비.ons"; image=pkg.with_suffix(".obc")
    pkg.write_bytes((previous/pkg.name).read_bytes()); native_text("build",pkg,image)
    assert image.read_bytes()==(previous/image.name).read_bytes()
    trace=native_text("trace-tasks",image)
    assert [json.loads(line) for line in trace.splitlines()]==task["cases"]["dinner"]["trace"]
    assert native_text("run",pkg)==native_text("run",image)=="성공(성공(13))"
    task_files={image.name:image.read_bytes(),pkg.name:pkg.read_bytes(),"저녁준비.trace.jsonl":trace.encode()}
tv=oracle["task_views"]
assert all(tv[k]==old["task_views"][k] for k in ("sizes","image_sha256","roundtrip_package_sha256"))
assert set(tv["sizes"])==set(tv["samples"])==projection_keys
assert all(len(v)==9 and all(s["value"]=="성공(성공(13))" for s in v) for v in tv["samples"].values())
clock_files={}
clock_src=ROOT/"examples/circuits/점수기록.omni"
clock_cfg=clock_src.with_suffix(".clock")
clock_wave=clock_src.with_suffix(".wave")
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
    output=Path(folder)/"점수기록.v"
    native_text("build-clock",clock_src,clock_cfg,output)
    assert native_text("verify-clock",clock_src,clock_cfg,output)=="OK"
    mapping=native_text("map-clock",clock_src,clock_cfg)
    assert sha(output)==json.loads(mapping)["sha256"]==clock["cases"][0]["hdl_sha256"]
    trace=native_text("sim-clock",clock_src,clock_cfg,clock_wave)
    rows=[json.loads(line) for line in trace.splitlines()]
    assert rows[0]["after"]==["0bXXXX"]*2 and rows[-1]["after"]==["0b0010","0b0001"]
    assert native_text("run",clock_src)=="점수판(점수: 2, 직전점수: 1)"
    clock_files={output.name:output.read_bytes(),"점수기록.map.json":mapping.encode(),"점수기록.trace.jsonl":trace.encode()}
cv=oracle["clock_views"]
assert all(cv[key]==old["clock_views"][key] for key in ("sizes","image_sha256","roundtrip_package_sha256"))
assert set(cv["sizes"])==set(cv["samples"])==projection_keys
assert all(len(v)==9 and all(s["value"]=="점수판(점수: 2, 직전점수: 1)" for s in v) for v in cv["samples"].values())
net_files={}
for binary in (exe,debug):
    result=reports[binary.stem+"-circuits.json"]
    assert result["sat"]==len(result["cases"])==42 and result["negative_control"] and result["views"]==12
    assert result["cases"]==circuit["cases"] and result["version"].startswith("Yosys ")
for row in circuit["cases"][:2]:
    name=row["name"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        s=ROOT/"examples/circuits"/(name+".omni")
        h=Path(folder)/(name+".v")
        assert sha(s)==row["source_sha256"]
        native_text("build-circuit",s,name,h)
        assert native_text("verify-circuit",s,name,h)=="OK"
        m=native_text("netlist",s,name)
        assert sha(h)==json.loads(m)["sha256"]==row["hdl_sha256"]
        assert native_text("sim-circuit",s,"주함수")==native_text("run",s)
        net_files[h.name]=h.read_bytes()
        net_files[name+".net.json"]=m.encode()
bit_rows={r["width"]:r for r in bits["comparisons"]}
for w in range(1,65):
    source,count=bit_matrix(w)
    row=bit_rows[w]
    assert row["source"]==digest(source.encode()) and row["checks"]==count==92 and row["value"]=="0"
assert len({tuple(r["inputs"]) for r in bits["adder"]})==8
assert all(int(r["value"],2)==sum(r["inputs"]) for r in bits["adder"])
for binary in (exe,debug,stress):
    info=reports[binary.stem+"-bits.json"]
    assert info["passed"] and info["methods"]>=10 and info["executable_sha256"]==sha(binary)
    rows=info["comparisons"]
    assert len(rows)==len({c["width"] for c in rows})==(5 if binary==stress else 64)
    assert all(c==bit_rows[c["width"]] for c in rows)
    assert info["checks"]==len(rows)*92 and info["adder"]==bits["adder"]
bit_files={}
bit_outputs={"불빛":{"주함수":"성공(0b0110)","범위밖":'실패("E_RANGE")',"윗부분":"성공(0b101)","음수해석":"-1","양수해석":"15"},
             "한자리덧셈":{"주함수":"0b10"},"여덟자리덧셈":{"주함수":"성공(510)"}}
for base,entries in bit_outputs.items():
    bv=oracle["bit_views"][base]
    if base in old["bit_views"]:
        for key in ("sizes","image_sha256","roundtrip_package_sha256"):
            assert bv[key]==old["bit_views"][base][key]
    assert set(bv["sizes"])==set(bv["samples"])==projection_keys
    for samples in bv["samples"].values():
        assert len(samples)==oracle["repeats"] and all(s["value"]==entries["주함수"] for s in samples)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        s=Path(folder)/(base+".omni")
        s.write_bytes((ROOT/"examples/circuits"/s.name).read_bytes())
        b=s.with_suffix(".obc")
        native_text("build",s,b)
        bit_files[b.name]=b.read_bytes()
        for entry,want in entries.items():
            a=Path(folder)/(base+"-"+entry+".elf")
            native_text("build-rv64",s,a,entry)
            assert native_text("verify-rv64",a,s,entry)==want==independent(segment(a))[0]
            bit_files[a.name]=a.read_bytes()
        s.unlink()
        for entry,want in entries.items():
            assert native_text("run",b,entry)==native_text("run-rv64",Path(folder)/(base+"-"+entry+".elf"))==want
by_type={c["type"]:c for c in machine["comparisons"]}
from test_fixed import matrix,ty
for w in range(1,65):
    for signed in (False,True):
        source,count=matrix(w,signed)
        row=by_type[ty(w,signed)]
        assert row["source"]==digest(source.encode()) and row["checks"]==count==72 and row["value"]=="0"
for binary in (exe,debug,stress):
    info=reports[binary.stem+"-fixed.json"]
    assert info["passed"] and info["methods"]>=11 and info["executable_sha256"]==sha(binary)
    rows=info["comparisons"]
    assert len(rows)==len({c["type"] for c in rows})==(6 if binary==stress else 128)
    assert all(c==by_type[c["type"]] for c in rows)
    assert info["checks"]==len(rows)*72
mv=oracle["machine_views"]
for k in ("sizes","image_sha256","roundtrip_package_sha256"):
    assert mv[k]==old["machine_views"][k]
assert set(mv["sizes"])==set(mv["samples"])==projection_keys
for samples in mv["samples"].values():
    assert len(samples)==oracle["repeats"] and all(s["value"]=='실패("E_RANGE")' for s in samples)
fixed_files={}
outputs={"주함수":'실패("E_RANGE")',"순환예제":"0","포화예제":"255","일반예제":"256"}
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
    s=Path(folder)/"한칸.omni"
    s.write_bytes((ROOT/"examples/numbers/한칸.omni").read_bytes())
    b=s.with_suffix(".obc")
    native_text("build",s,b)
    fixed_files[b.name]=b.read_bytes()
    for name,want in outputs.items():
        a=Path(folder)/("한칸-"+name+".elf")
        native_text("build-rv64",s,a,name)
        assert native_text("verify-rv64",a,s,name)==want==independent(segment(a))[0]
        fixed_files[a.name]=a.read_bytes()
    s.unlink()
    for name,want in outputs.items():
        assert native_text("run",b,name)==native_text("run-rv64",Path(folder)/("한칸-"+name+".elf"))==want
for binary in (exe,debug):
    info=reports[binary.stem+"-rv64.json"]
    assert info["passed"] and info["methods"]>=10 and info["executable_sha256"]==sha(binary)
    assert len(info["comparisons"])>=188 and info["comparisons"]==rv["comparisons"]
rv_files={}
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
    s=Path(folder)/rv_source.name
    s.write_bytes(rv_source.read_bytes())
    a,b=s.with_suffix(".elf"),s.with_suffix(".bin")
    for p in (a,b):
        native_text("build-rv64",s,p)
        assert native_text("verify-rv64",p,s)=="140"
        rv_files[p.name]=p.read_bytes()
    raw=segment(a)
    loc=native_text("map-rv64",s)
    rv_files["연속득점.map.json"]=loc.encode()
    assert raw==b.read_bytes() and json.loads(loc)["sha256"]==digest(raw)
    assert any(r["source"]==sha(s) and r["image"]==digest(raw) for r in rv["comparisons"])
    s.unlink()
    initial=previous/"score16-initial.bin"
    assert raw==(previous/"연속득점.bin").read_bytes()
    rv_files[initial.name]=initial.read_bytes()
    assert independent(raw)==independent(initial.read_bytes())==("140",65568,999903)
    trial={name:dict(bytes=p.stat().st_size,**json.loads(native_text("run-rv64",p,"--stats")))
           for name,p in (("individual",initial),("grouped",b))}
    assert trial["individual"]==dict(bytes=892,instructions=520,stack_peak=80,value="140")
    assert trial["grouped"]==dict(bytes=668,instructions=426,stack_peak=80,value="140")
    assert native_text("run-rv64",a)=="140"
for name,raw in bit_files.items():
    assert raw==(previous/name).read_bytes()
for name,raw in net_files.items(): assert raw==(previous/name).read_bytes()
for name,raw in clock_files.items(): assert raw==(previous/name).read_bytes()
destination.mkdir(parents=True, exist_ok=True)
for name,raw in scope_files.items(): (destination/name).write_bytes(raw)
for name,raw in task_files.items(): (destination/name).write_bytes(raw)
for name,raw in clock_files.items(): (destination/name).write_bytes(raw)
for name,raw in net_files.items(): (destination/name).write_bytes(raw)
for name,raw in fixed_files.items(): assert raw==(previous/name).read_bytes()
for name,raw in bit_files.items(): (destination/name).write_bytes(raw)
for name,raw in rv_files.items(): (destination/name).write_bytes(raw)
for name,raw in fixed_files.items(): (destination/name).write_bytes(raw)
assert subprocess.check_output([exe,"run",gc_base/"pressure14.obc"],env=environment,timeout=10).strip()==b"1"
experiment=previous/"memory-before-inline.json"
if experiment.is_file():
    shutil.copy2(experiment,destination/experiment.name)
for name in reports:
    shutil.copy2(ROOT / "build" / name, destination / name)
shutil.copy2(measurement, destination / measurement.name)
shutil.copy2(numbers, destination / numbers.name)
for name,data in tree_files.items():
    (destination/name).write_bytes(data)
(destination / "선수.obc").write_bytes(player_image)
(destination / "경기.obc").write_bytes(module_image)
(destination / "리그.obc").write_bytes(linked_image)
for name in ("main-analysis.log", "number-analysis.log"):
    shutil.copy2(ROOT / "build" / name, destination / name)
(destination / "first-steps-output.txt").write_text(launcher_text, encoding="utf-8")

paths = sorted((ROOT / "src/seed").glob("*")) + sorted((ROOT / "examples").rglob("*.omni"))
paths.extend([clock_cfg,clock_wave])
paths.append(example)
paths.append(module_package)
paths.append(import_lock)
paths.append(ROOT/"examples/edit/두번.fragment")
paths += [ROOT / "build.ps1", ROOT / "첫걸음.cmd"] + sorted((ROOT / "tests").glob("*.*"))
manifest = {
    "context_date": "2026-12-08", "version": version, "status": "verified explicit task scopes, cancellation and typed failure reports",
    "scopes":{"sha256":{p:sha(destination/p) for p in (*scope_files,"omnis-scopes.json","omnis-debug-scopes.json","omnis-gc-stress-scopes.json")},
              "cases":len(scope["cases"]),"views":len(scope["views"]),"example":scope["cases"]["screen-close"]["value"],
              "limits":"단일 실행 흐름이다. 외부 자원 정리 콜백·감독 구역으로의 소유권 이동은 후속이다."},
    "tasks":{"sha256":{p:sha(destination/p) for p in (*task_files,"task-costs.json","omnis-tasks.json","omnis-debug-tasks.json","omnis-gc-stress-tasks.json")},
             "cases":len(task["cases"]),"checks":"소스·저장 패키지·독립 실행 명령·메모리 강제 회수 및 판본 재사용",
             "max_active":64,"dinner":task["cases"]["dinner"]["value"],
             "scope":"단일 실행 흐름의 협력 실행. 실제 코어 병렬성, 대기 효과를 자동 삽입하는 편집기, 채널은 후속이다. 명시적 하위 구역은 scopes에 기록했다."},
    "clock":{"sha256":{p:sha(destination/p) for p in (*clock_files,"omnis-clock.json","omnis-debug-clock.json")},
             "simulator":clock["oracle"],"events_per_build":clock["events"],"four_state_inputs":64,
             "transition_proof":"점수판의 임의의 같은 이전 상태와 같은 두 값 입력에서 한 상승 에지 뒤의 두 출력이 독립 정답식과 같다."},
    "circuits":{"sha256":{p:sha(destination/p) for p in (*net_files,"omnis-circuits.json","omnis-debug-circuits.json")},
                "proofs_per_build":circuit["sat"],"test_only":circuit["version"],"views":circuit["views"],
                "scope":"조합 회로 42개의 이진 입력 전체. 순차 회로·시간·전력·물리 구현은 대상 밖이다."},
    "bits":{"sha256":{p:sha(destination/p) for p in (*bit_files,"omnis-bits.json","omnis-debug-bits.json","omnis-gc-stress-bits.json")},
            "types":len(bit_rows),"predicates_per_build":bits["checks"],"methods":bits["methods"],
            "stress_predicates":reports["omnis-gc-stress-bits.json"]["checks"],"full_adder_rows":len(bits["adder"]),
            "no_source_empty_PATH":bit_outputs},
    "fixed":{"sha256":{p:sha(destination/p) for p in (*fixed_files,"omnis-fixed.json","omnis-debug-fixed.json","omnis-gc-stress-fixed.json")},
             "types":len(by_type),"predicates_per_build":machine["checks"],"methods":machine["methods"],
             "stress_predicates":reports["omnis-gc-stress-fixed.json"]["checks"],"no_source_empty_PATH":outputs},
    "rv64":{"sha256":{p:sha(destination/p) for p in (*rv_files,"omnis-rv64.json","omnis-debug-rv64.json")},
            "tests_per_build":rv["methods"],"independent_per_build":len(rv["comparisons"]),
            "unicorn":rv["unicorn"],"pyelftools":rv["pyelftools"],"tick_grouping":trial,
            "remaining_ticks":999903,"no_source_empty_PATH":"140"},
    "memory":{"file":"memory.json","sha256":sha(destination/"memory.json"),"stress_sha256":sha(stress),
              "tests":reports["omnis-memory.json"]["methods"],"stress_skips":reports["omnis-gc-stress-memory.json"]["skipped"],
              "before_inline_trial":sha(experiment) if experiment.is_file() else None,
              "empty_PATH_pressure14":"1"},
    "compiler": "Zig 0.17.0 / C11", "target": "x86_64-windows-gnu, CPU x86_64",
    "executable": {"path": "build/omnis.exe", "bytes": exe.stat().st_size, "sha256": sha(exe)},
    "debug_executable": {"path": "build/omnis-debug.exe", "sha256": sha(debug)},
    "integration_cases_per_build": reports["test-report.json"]["cases"],
    "integration_run_comparisons": {k:reports[k]["ir_comparisons"] for k in ("test-report.json","test-report-debug.json")},
    "bytecode_comparisons": {k:reports[k]["obc_comparisons"] for k in ("test-report.json","test-report-debug.json")},
    "bytecode_tests_per_build": reports["omnis-bytecode.json"]["methods"],
    "obc_baseline": {"file":"../"+previous.name+"/"+before.name,"sha256":sha(before)},
    "projection_tests_per_build":reports["omnis-projection.json"]["methods"],
    "pinned_roundtrips":sum(len(c["native_views"]["sizes"]) for c in oracle["cases"])+sum(len(m["sizes"]) for m in modules.values())
                        +len(sv["sizes"])+len(tv["sizes"])+len(cv["sizes"])+len(mv["sizes"])+sum(len(v["sizes"]) for v in oracle["bit_views"].values()),
    "module_tests_per_build":reports["omnis-modules.json"]["methods"],
    "import_tests_per_build":reports["omnis-imports.json"]["methods"],
    "linked_image":{"file":"리그.obc","sha256":sha(destination/"리그.obc"),"bytes":len(linked_image),
                    "empty_PATH_inputs_removed":"12","verified_rebuild":True},
    "module_image":{"file":"경기.obc","sha256":sha(destination/"경기.obc"),"empty_PATH_source_removed":"[12, 30]"},
    "projection_baseline":{"file":"../"+previous.name+"/"+before.name,"sha256":sha(before)},
    "arithmetic":{"file":numbers.name,"sha256":sha(numbers),"trials":arithmetic["verified"],
                  "seven_parts":exact},
    "tree_edit_tests_per_build":reports["omnis-tree-edit.json"]["methods"],
    "ordering_examples":reports["omnis-tree-edit.json"]["ordering_examples"],
    "tree_edit_outputs":tree_example,
    "tree_edit_sha256":{name:sha(destination/name) for name in tree_files},
    "empty_PATH_source_removed": {"file":"선수.obc","sha256":hashlib.sha256(player_image).hexdigest(),"result":saved_result},
    "core_ir_tests_per_build": reports["omnis-core-ir.json"]["methods"],
    "empty_PATH_revision_runs":series,
    "97_function_lowering":{"full":97,"selected":3,"series_measurement":large["revision_series"]},
    "measurement": {"file":measurement.name,"sha256":sha(measurement),"cases":len(oracle["cases"]),
                    "samples_per_engine_per_case":oracle["repeats"],"bench_sha256":oracle["bench_sha256"]},
    "empty_PATH_ir_package_run":"5",
    "identity_test_methods_per_build": reports["omnis-identity.json"]["methods"],
    "package_test_methods_per_build": reports["omnis-package.json"]["methods"],
    "variant_test_methods_per_build": reports["omnis-variants.json"]["methods"],
    "collection_test_methods_per_build": reports["omnis-collections.json"]["methods"],
    "record_test_methods_per_build": reports["omnis-records.json"]["methods"],
    "dependency_test_methods_per_build": reports["omnis-dependencies.json"]["methods"],
    "structure_test_methods_per_build": reports["omnis-structure.json"]["methods"],
    "player_field_impact": player_impact, "existing_package_patch": structure_example,
    "dependency_views_checked_against_ons_and_executed": [
        {"case": case["case"], "roots": case["dependency_roots"], "value": case["value"],
         "sizes": case["sizes"]["dependency_focus"]} for case in oracle["cases"]],
    "empty_PATH_player_example": players,
    "empty_PATH_scoreboard_example": score_results,
    "empty_PATH_contact_example": contact_results,
    "debug_integration_cases": reports["test-report-debug.json"]["cases"],
    "malformed_input_cases": reports["fuzz-report.json"]["cases"],
    "static_analysis": reports["analysis-report.json"],
    "empty_PATH_native_run": {"exit": native.returncode, "stdout": native.stdout.decode().strip()},
    "empty_PATH_package_run": {"exit": packaged.returncode, "stdout": packaged.stdout.decode().strip()},
    "launcher_exit": launcher.returncode,
    "source_sha256": {str(path.relative_to(ROOT)).replace("\\", "/"): sha(path) for path in paths if path.is_file()},
    "dll_imports": reports["pe-report.json"]["direct_dll_imports"],
    "limits": ["현재 Windows x64 환경과 명시된 시험 범위의 결과다.",
               "잠금 파일은 직접 연결할 패키지와 모듈의 판본을 지정한다. 간접 의존·전자서명·권한 격리·동적 적재는 미구현이다.",
               "OBC1은 옴니스 실행기를 사용한다. OM-RV1 기계어는 정수·논리의 일부 연산을 지원한다. 보드 두 종류의 모의 실행 결과이며 실제 칩에서 검증하지 않았다.",
               "서명 검사는 없다. verify-rv64는 주어진 코드로 재생성한 명령이 같은지 확인하며 제작자의 신원은 확인하지 않는다.",
               "두 실행 경로가 파서·자료형 검사·수 연산을 공유한다. 독립 구현 두 개의 상호 증명이 아니며 메모리 예산이 소진되는 지점은 다를 수 있다.",
               "전체 설계·전체 입력·다른 운영체제·장시간 서비스의 검증이 아니다.",
               "컴파일러 자체는 C와 Windows에 의존한다. 자기 컴파일과 자체 OS는 미구현이다.",
               "실패 전파는 같은 오류 자료형을 지원한다. 작업 취소 사유는 기다림 결과로 전달한다. 자원 정리 실패와 사용자 정의 갈래는 후속 범위다.",
               "계산 중 도달할 수 없는 값은 지정된 시점에 회수한다. 활성 함수의 지역 칸은 보수적으로 유지한다. 협력 작업은 한 실행 흐름을 공유한다. 실시간 보장·여러 코어의 병렬 실행·메모리 자동 분할은 후속 범위다.",
               "새 설계 선택을 사용자 승인으로 바꾸지 않았다."],
}
(destination / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({key: manifest[key] for key in ("status", "executable", "integration_cases_per_build",
      "debug_integration_cases", "malformed_input_cases", "empty_PATH_native_run", "launcher_exit")}, ensure_ascii=False, indent=2))

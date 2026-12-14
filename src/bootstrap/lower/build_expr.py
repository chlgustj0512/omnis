"""Build an ordinary Omnis bytecode image using the Omnis expression lowerer."""
import argparse
import hashlib
import json
import re
from itertools import groupby
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments/ai_view"))
from source_expression import parser_source
from source_tokens import unbox

EXE = ROOT / "build/omnis.exe"
LINKER = ROOT / "build/omnis-expr-link.exe"
FLOW_LINKER = ROOT / "build/omnis-flow-link.exe"
FLOW_SOURCE = Path(__file__).with_name("문장명령.omni")
BIND_SOURCE = ROOT / "src/bootstrap/bind/지역계약.omni"
CALL_SOURCE = ROOT / "src/bootstrap/bind/호출계약.omni"
CONTEXT_SOURCE = ROOT / "src/bootstrap/bind/문맥계약.omni"
OPERATOR_SOURCE = ROOT / "src/bootstrap/bind/연산계약.omni"
INFERENCE_SOURCE = ROOT / "src/bootstrap/bind/형식추론.omni"
WIDTH_SOURCE = ROOT / "src/bootstrap/bind/폭검사.omni"
BIND_LINKER = ROOT / "build/omnis-bind-link.exe"


def run(args):
    result = subprocess.run(args, capture_output=True, timeout=180)
    if result.returncode:
        raise ValueError(result.stderr.decode("utf8", "replace").strip() or f"실행기 종료값 {result.returncode}")
    return result.stdout


def prepare(directory, exe=EXE):
    src = directory / "식생성기.omni"
    src.write_bytes(parser_source() + b"\n" + Path(__file__).with_name("식명령.omni").read_bytes())
    image = src.with_suffix(".obc")
    run([exe, "build", src, image])
    return image


def prepare_binder(work, compiler, exe, *, calls=False, context=False, operators=False, widths=False):
    operators = operators or widths
    image = work / "local.obc"
    if compiler is None:
        source = BIND_SOURCE
        if calls or context or operators:
            parts = [BIND_SOURCE, CALL_SOURCE]
            name = "호출검사기.omni"
            if context or operators:
                parts.append(CONTEXT_SOURCE)
                name = "문맥검사기.omni"
            if operators:
                parts.append(OPERATOR_SOURCE)
                name = "연산검사기.omni"
            data = b"\n".join(p.read_bytes() for p in parts)
            if widths:
                # These checked-in, one-statement-per-line bootstrap fragments refer
                # to declarations by name. Their private display paths overlap the
                # standalone inference engine's. Relocate only the joined scratch copy.
                data = re.sub(rb"(?m)^([0-9]+)(?=[ -])", lambda m: str(100 + int(m[1])).encode(), data)
                data = b"\n".join((data, INFERENCE_SOURCE.read_bytes(), WIDTH_SOURCE.read_bytes()))
                name = "폭검사기.omni"
            source = work / name
            source.write_bytes(data)
        run([exe, "build", source, image])
    else:
        shutil.copyfile(compiler, image)
    return image


def lock_arguments(work, lock, libraries, calls):
    if lock is None:
        if libraries:
            raise ValueError("의존 패키지에는 기준 --lock 파일이 필요합니다.")
        return [], {}
    if not calls:
        raise ValueError("잠금 파일은 호출 또는 문맥 빌드·조회에 지정하세요.")
    frozen = work / "dependencies"
    frozen.mkdir()
    lock_copy = frozen / "input.lock"
    shutil.copyfile(lock, lock_copy)
    args = ["--lock", lock_copy]
    origins = {lock_copy: lock}
    for i, path in enumerate(libraries):
        folder = frozen / str(i)
        folder.mkdir()
        target = folder / path.name
        shutil.copyfile(path, target)
        args.extend(["--library", target])
        origins[target] = path
    return args, origins


def run_snapshot(command, origins):
    try:
        return run(command)
    except ValueError as exc:
        message = str(exc)
        for snapshot, source in origins.items():
            message = message.replace(str(snapshot), str(source))
        raise ValueError(message) from None


def group_contexts(report):
    """Keep one statement per consecutive group; row order and all fields survive."""
    groups = []
    for statement, rows in groupby(report["contexts"], key=lambda row: row["statement"]):
        groups.append({"statement": statement, "expressions": [
            {key: value for key, value in row.items() if key != "statement"} for row in rows]})
    return {**{k:v for k,v in report.items() if k != "contexts"},
            "format": "context-groups-v1", "groups": groups}


def expand_contexts(report):
    if report.get("format") != "context-groups-v1":
        raise ValueError("문맥 묶음의 판본을 확인하세요.")
    rows = [{**row, "statement": group["statement"]} for group in report["groups"] for row in group["expressions"]]
    return {**{k:v for k,v in report.items() if k not in ("format","groups")}, "contexts": rows}


def contract_profile(context, operators, widths=False):
    if widths:
        return "--width-contracts"
    if operators:
        return "--operator-contracts"
    return "--context-contracts" if context else "--call-contracts"


def checked_locals(source, compiler=None, exe=EXE, *, statement=None, calls=False, context=False, grouped=False,
                   operators=False, widths=False, op=None, lock=None, libraries=()):
    operators = operators or widths
    if op is not None and not operators:
        raise ValueError("연산 선택은 --show-operators 조회에서 사용하세요.")
    if operators and (context or grouped):
        raise ValueError("연산 조회와 문맥 조회를 각각 요청하세요.")
    if grouped and not context:
        raise ValueError("문장 묶음은 --show-context 조회에서 사용하세요.")
    calls = calls or context or operators
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        folder = work / "input"
        folder.mkdir()
        snapshot = folder / source.name
        data = source.read_bytes()
        snapshot.write_bytes(data)
        image = prepare_binder(work, compiler, exe, calls=calls, context=context, operators=operators, widths=widths)
        locked, origins = lock_arguments(work, lock, libraries, calls)
        origins[snapshot] = source
        command = [BIND_LINKER, "--local-view", snapshot, image]
        if calls:
            view = "--operator-view" if operators else "--context-view" if context else "--call-view"
            selection = ["--operator", op] if op is not None else []
            command = [BIND_LINKER, contract_profile(context, operators, widths), *locked, *selection, view, snapshot]
            if statement is not None:
                command.append(statement)
            command.append(image)
        report = json.loads(run_snapshot(command, origins))
        if statement is not None and not calls:
            key = "statementId" if report["revision"] is not None else "statement"
            selected = [use for use in report["uses"] if use[key] == statement]
            if not selected:
                label = "문장 고정 주소" if key == "statementId" else "문장 번호"
                raise ValueError(f"{label} {statement!r}에서 확인된 지역 읽기·쓰기가 없습니다.")
            report["uses"] = selected
        result = {"sourceSha256": hashlib.sha256(data).hexdigest(), **report}
        return group_contexts(result) if grouped else result


def lower_statement(exe, compiler, body, source, path, line, text):
    body.write_bytes(text.encode())
    result = subprocess.run([exe, "fold-file", compiler, "글자분석::시작", "글자분석::읽기",
                             "글자분석::명령완료", "--read-file", body, "--require-ok"],
                            capture_output=True, timeout=180)
    if result.returncode not in (0, 1) or not result.stdout:
        raise ValueError(f"{source} {path} ({line}) {result.stderr.decode('utf8', 'replace').strip()}")
    answer = json.loads(result.stdout)["root"]
    value = unbox(answer["payload"])
    if answer["tag"] != "ok":
        raise ValueError(f"{value['code']} {source.name} {path} (줄 {line + value['line'] - 1})")
    return [[i["op"], i["route"], i["word"]] for i in value]


def flow_plans(exe, compiler, sites):
    templates, bindings, indices = [], [], {}
    for number, form, shape in sites:
        key = form, tuple(shape)
        if key not in indices:
            args = [exe, "result-tree", compiler, "문장생성::생성", "--arg", json.dumps(form),
                    "--arg", json.dumps(shape, separators=(",", ":"))]
            root = json.loads(run(args))["root"]
            payload = unbox(root["payload"])
            if root["tag"] != "ok":
                raise ValueError(f"{payload} (문장 {number}, {form})")
            indices[key] = len(templates)
            templates.append([[cmd["op"], *cmd["args"]] for cmd in payload])
        bindings.append([number, indices[key]])
    return templates, bindings


def compile_program(source, output, *, compiler=None, exe=EXE, reuse=True, flow=False, flow_compiler=None,
                    bindings=False, binding_compiler=None, calls=False, context=False, operators=False, widths=False,
                    circuit=None, rv64=None, lock=None, libraries=()):
    if source.resolve() == output.resolve():
        raise ValueError("실행 파일을 저장할 새 경로를 지정하세요.")
    target = None
    if circuit is not None:
        target = ("circuit", circuit)
    if rv64 is not None:
        if target:
            raise ValueError("빌드할 출력 종류를 하나만 지정하세요.")
        target = ("rv64", rv64)
    widths = widths or target is not None
    operators = operators or widths
    calls = calls or context or operators
    bindings = bindings or binding_compiler is not None or calls
    flow = flow or flow_compiler is not None or bindings
    linker = BIND_LINKER if bindings else FLOW_LINKER if flow else LINKER
    if not linker.is_file():
        switch = "-BootstrapBind" if bindings else "-BootstrapFlow" if flow else "-BootstrapExpr"
        raise ValueError(f"프로젝트 루트에서 .\\build.ps1 {switch} 로 연결 도구를 만들어 주세요.")
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        snapshot = work / "input" / source.name
        snapshot.parent.mkdir()
        shutil.copyfile(source, snapshot)
        locked, origins = lock_arguments(work, lock, libraries, calls)
        origins[snapshot] = source
        bridge_args = []
        if bindings:
            bridge_args = [prepare_binder(work, binding_compiler, exe, calls=calls, context=context, operators=operators, widths=widths)]

        def link_tool(*args):
            profile = contract_profile(context, operators, widths)
            prefix = [linker, profile, *locked] if calls else [linker]
            if target and args[0]=="--link":
                prefix.extend(["--"+target[0],target[1]])
            return run_snapshot([*prefix, args[0], snapshot, *args[1:], *bridge_args], origins)

        sites = [json.loads(line) for line in link_tool("--sites").splitlines()]
        if compiler is None:
            compiler = prepare(work, exe)
        else:
            frozen_compiler = work / "compiler.obc"
            shutil.copyfile(compiler, frozen_compiler)
            compiler = frozen_compiler
        body = work / "statement"
        plan = []
        # Only surface-relative operand routes and operations are reusable.
        # The linker takes types, literal conversions, slots and lines from
        # each checked occurrence, even when both statements have equal text.
        schedules = {}
        generated = 0
        for number, path, line, text, *library_origin in sites:
            instructions = schedules.get(text)
            if instructions is None:
                origin = Path(library_origin[0]) if library_origin else source
                instructions = lower_statement(exe, compiler, body, origin, path, line, text)
                generated += 1
                if reuse:
                    schedules[text] = instructions
            plan.append([number, instructions])
        bundle = plan
        flow_stats = {}
        if flow:
            frozen_flow = work / "flow.obc"
            if flow_compiler is None:
                run([exe, "build", FLOW_SOURCE, frozen_flow])
            else:
                shutil.copyfile(flow_compiler, frozen_flow)
            shapes = [json.loads(row) for row in link_tool("--flow-sites").splitlines()]
            templates, statement_templates = flow_plans(exe, frozen_flow, shapes)
            bundle = [plan, templates, statement_templates]
            flow_stats = {"flowStatements": len(statement_templates), "uniqueFlowShapes": len(templates),
                          "flowForms": sorted({row[1] for row in shapes})}
        commands = work / "instructions.json"
        commands.write_bytes(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode())
        receipt = link_tool("--link", commands, output)
        if bindings:
            contracts = json.loads(receipt)
            if target:
                name,entry=target
                flow_stats[name] = {"entry":entry or None,**contracts.pop(name)}
            flow_stats["localContracts"] = contracts
    return {**flow_stats, "statements": len(plan), "generated": generated, "reused": len(plan) - generated,
            "expressionCommands": sum(
        inst[0] != "mark" for _, instructions in plan for inst in instructions)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--compiler", type=Path, help="준비된 옴니스 식 생성기(.obc) 재사용")
    parser.add_argument("--flow", action="store_true", help="문장·반복·분기 순서도 옴니스로 생성")
    parser.add_argument("--flow-compiler", type=Path, help="준비된 옴니스 문장 생성기(.obc) 재사용")
    parser.add_argument("--bindings", action="store_true", help="지역 선언 연결·자리 배치·자료형 호환을 옴니스로 검사")
    parser.add_argument("--calls", action="store_true", help="모듈 후보·접근 허용·인자와 묶음 칸 자리까지 옴니스로 검사")
    parser.add_argument("--context", action="store_true", help="목록과 갈래의 자료형을 정할 근거까지 옴니스로 선택")
    parser.add_argument("--operators", action="store_true", help="산술·비교·논리 연산의 자료형까지 옴니스로 검사")
    parser.add_argument("--widths", action="store_true", help="고정 폭 정수와 비트열까지 옴니스로 검사. --show-operators에 붙이면 폭 연산도 조회")
    targets=parser.add_mutually_exclusive_group()
    targets.add_argument("--circuit", metavar="함수", help="지정한 진입 함수를 폭 검사 후 조합 회로 Verilog 파일로 빌드")
    targets.add_argument("--rv64", metavar="함수", nargs="?", const="", help="폭 검사 후 OM-RV1용 ELF 또는 BIN 생성. 생략하면 주함수")
    parser.add_argument("--lock", type=Path, help="외부 패키지를 지정하는 기준 잠금 파일")
    parser.add_argument("--library", type=Path, action="append", default=[], help="잠금 파일의 의존 패키지 (여러 번 사용 가능)")
    parser.add_argument("--binding-compiler", type=Path, help="미리 만든 검사기(.obc). --calls와 --show-calls에는 호출 계약을 포함한 판본 사용")
    view_group = parser.add_mutually_exclusive_group()
    view_group.add_argument("--show-bindings", action="store_true", help="검사기가 연결한 지역 선언·자료형을 JSON으로 조회")
    view_group.add_argument("--show-calls", action="store_true", help="함수·묶음 호출과 칸 읽기의 대상, 인자 순서와 자료형 조회")
    view_group.add_argument("--show-context", action="store_true", help="목록과 갈래의 자료형 및 그 근거 조회")
    view_group.add_argument("--show-operators", action="store_true", help="검사된 연산의 소속 함수, 피연산자와 결과 자료형 조회")
    parser.add_argument("--op", help="지정한 연산만 조회 (예: /, ^, 그리고)")
    parser.add_argument("--group-context", action="store_true", help="문맥 조회에서 각 문장 정보를 한 번만 표시")
    parser.add_argument("--at-statement", help="조회 범위를 한 문장으로 제한 (일반 원문은 번호, 정규 패키지는 문장 고정 주소)")
    args = parser.parse_args()
    try:
        if args.op is not None and not args.show_operators:
            parser.error("--op는 --show-operators와 함께 사용하세요.")
        if args.group_context and not args.show_context:
            parser.error("--group-context는 --show-context 조회에서 사용하세요.")
        if args.show_bindings or args.show_calls or args.show_context or args.show_operators:
            if (args.operators or args.widths) and not args.show_operators:
                parser.error("연산 조회에는 --show-operators를 사용하세요.")
            if args.context and not args.show_context:
                parser.error("문맥 조회에는 --show-context를 사용하세요.")
            if args.show_bindings and args.calls:
                parser.error("호출 정보는 --show-calls로 조회하세요.")
            if args.output or args.compiler or args.flow_compiler or args.circuit is not None or args.rv64 is not None:
                parser.error("조회에서는 출력 파일이나 식·문장 생성기를 지정할 수 없습니다.")
            result = checked_locals(args.source, args.binding_compiler, statement=args.at_statement,
                                    calls=args.show_calls, context=args.show_context, grouped=args.group_context,
                                    operators=args.show_operators, widths=args.widths, op=args.op,
                                    lock=args.lock, libraries=args.library)
        else:
            if args.at_statement is not None:
                parser.error("--at-statement는 조회 옵션과 함께 사용하세요.")
            if not args.output:
                parser.error("새 실행 파일 이름 또는 조회 옵션을 지정하세요.")
            result = compile_program(args.source, args.output, compiler=args.compiler,
                                     flow=args.flow, flow_compiler=args.flow_compiler,
                                     bindings=args.bindings, binding_compiler=args.binding_compiler, calls=args.calls,
                                     context=args.context, operators=args.operators, widths=args.widths, circuit=args.circuit, rv64=args.rv64,
                                     lock=args.lock, libraries=args.library)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(result,ensure_ascii=not (args.show_bindings or args.show_calls or args.show_context or args.show_operators)))

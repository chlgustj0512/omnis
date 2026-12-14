"""Explain one file offset or the program result from an unmodified native capture."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from file_sites import check_read
from member_history import Members, OPERATIONS
from wait_view import add_site, capture_header, integer


ARITY = {"literal": (0,), "empty": (0,), "boundary": (0,), "math": (1, 2),
         **dict.fromkeys(("read", "write", "argument", "return", "unpack", "wrap", "send", "receive", "wait"), (1,))}


def place(raw):
    if (not isinstance(raw, list) or len(raw) != 3 or any(type(n) is not int for n in raw)
            or raw[0] < 0 or not 0 <= raw[1] <= 64 or (raw[1] == 0 and raw[2] not in (0, 1))):
        raise ValueError("invalid runtime location")
    return tuple(raw)


def event_number(text):
    if not re.fullmatch(r"e?[1-9][0-9]*",text):
        raise argparse.ArgumentTypeError("사건 주소는 e49 또는 49처럼 적습니다.")
    return int(text.removeprefix("e"))


def direct_value_chain(packet, *, stop_at_operation=False):
    """Follow the selected value, never the address that selected it."""
    nodes={row[0]:row for row in packet["steps"]}
    row=nodes[packet["root"]]
    while True:
        yield row
        if row[1]=="literal": return
        kind,parents=row[1],row[6]
        if kind=="replacement-value": parent=parents[1]
        elif kind in ("read","write","argument","return","field","element","array-get"):
            parent=parents[0]
        elif stop_at_operation: return
        else: raise ValueError("한 정수 상수에 직접 연결되지 않습니다. 전체 출처를 펼치세요.")
        row=nodes[parent]


def constant_origin(packet, package_bytes):
    """Locate a whole integer initializer in the captured package. Read-only."""
    if (not packet.get("selectedMembers") or "root" not in packet
            or any(m["state"]!="value" for m in packet["selectedMembers"])):
        raise ValueError("실행 결과에서 정수가 든 칸 하나를 선택하세요.")
    if hashlib.sha256(package_bytes).hexdigest()!=packet["artifactSha256"]:
        raise ValueError("출처 기록과 정규 패키지의 지문이 다릅니다.")
    package=json.loads(package_bytes)
    if not packet.get("packageRevision") or package.get("revision")!=packet["packageRevision"]:
        raise ValueError("정규 패키지의 기준 판본이 맞지 않습니다.")
    for row in direct_value_chain(packet):
        if row[1]=="literal": break
    site=packet["sites"][str(row[2])]
    uid=site.get("id")
    decl=next((n for n in package["nodes"] if n["id"]==uid),None)
    if (len(row)!=8 or site["unit"]!=0 or not decl or decl["kind"]!="const" or
            decl["attributes"].get("value")!=["integer",row[7]]):
        raise ValueError("선택한 값이 패키지의 정수 상수 선언 전체와 일치하지 않습니다.")
    return {k:packet[k] for k in ("artifactSha256","packageRevision","captureSha256")} | {
        "format":"omnis-member-constant/1","path":[{k:m[k] for k in ("member","through","state") if k in m}
                                                   for m in packet["selectedMembers"]],
        "event":row[0],"statement":site,"value":row[7]}


def terms(packet):
    """Resolve copy/transfer steps in an integer offset; original event IDs remain addresses."""
    if "fileRead" not in packet:
        raise ValueError("계산식 보기는 정수 위치를 사용한 파일 읽기를 선택해야 합니다.")
    visible, aliases = [], {}
    for seq, kind, site, pc, actor, depth, inputs, *detail in packet["steps"]:
        if kind=="replacement-value":
            # The first input chose the destination; the second supplied the value.
            aliases[seq]=aliases[inputs[1]]
        elif kind in ("read", "write", "argument", "return", "unpack", "wrap", "wait", "send", "receive",
                    "iterator", "field", "at", "element", "array-get", "array-at"):
            aliases[seq] = aliases[inputs[0]]
        else:
            aliases[seq] = seq
            visible.append([seq, kind, site, pc, actor, depth, [aliases[k] for k in inputs], *detail])
    if packet["format"]=="omnis-operand-answer/2":
        # The index expression is separately available as address evidence.
        # The arithmetic view follows the selected value only.
        keep={aliases[packet["root"]]}
        for row in reversed(visible):
            if row[0] in keep: keep.update(row[6])
        visible=[r for r in visible if r[0] in keep]
    sites = {r[2] for r in visible} | {packet["fileRead"]["site"]}
    return {**packet, "format": "omnis-offset-terms/1", "root": aliases[packet["root"]],
            "sites": {k:v for k,v in packet["sites"].items() if int(k) in sites}, "steps": visible}


def select_inputs(packet, paths):
    """Follow explicitly requested branches in a checked arithmetic expression."""
    short = terms(packet)
    nodes = {r[0]:r for r in short["steps"]}
    selected = []
    for path in paths:
        if not isinstance(path, str) or not re.fullmatch(r"[12](?:\.[12])*", path):
            raise ValueError("항의 경로는 1, 2, 2.1처럼 적습니다.")
        row = nodes[short["root"]]
        for part in path.split("."):
            index = int(part)-1
            if row[1] != "math" or index >= len(row[6]):
                raise ValueError(f"계산식에서 확인할 수 없는 항입니다 ({path}).")
            row = nodes[row[6][index]]
        item = {"path":path, "event":row[0], "kind":row[1], "statement":short["sites"][str(row[2])],
                "pc":row[3], "actor":row[4], "depth":row[5]}
        if len(row)>7: item["detail"]=row[7]
        selected.append(item)
    return {k:v for k,v in short.items() if k in ("captureSha256","artifactSha256","packageRevision")} | {
        "format":"omnis-offset-inputs/1","fileRead":packet["fileRead"]["occurrence"],"inputs":selected}


def named_terms(packet, *, event_refs=False):
    short = terms(packet)
    rows = []
    for seq, kind, site, pc, actor, depth, inputs, *detail in short["steps"]:
        if event_refs:
            seq = f"e{seq}"
            inputs = [f"e{k}" for k in inputs]
        row = {"eventId":seq,"kind":kind,"site":site,"pc":pc,"actor":actor,"depth":depth}
        if len(inputs)==2:
            row.update(leftEventId=inputs[0],rightEventId=inputs[1])
        elif inputs:
            row["inputEventId"]=inputs[0]
        if detail:
            key = {"literal":"literalValue","math":"operator"}.get(kind,"detail")
            row[key]=detail[0]
        rows.append(row)
    return {k:v for k,v in short.items() if k!="columns"} | {
        "format":"omnis-offset-event-refs/1" if event_refs else "omnis-named-offset-terms/1",
        "root":f"e{short['root']}" if event_refs else short["root"],"steps":rows}


def explain(lines, *, file_read=None, digest=None, event_id=None, member_path=()):
    if file_read is not None and (type(file_read) is not int or file_read < 1):
        raise ValueError("파일 읽기 순번은 1부터 셉니다.")
    if event_id is not None and (type(event_id) is not int or event_id<1 or file_read is not None):
        raise ValueError("파일 읽기와 사건 중 조회할 기준 하나를 선택하세요.")
    checksum = hashlib.sha256()
    sites, latest, nodes = {}, {}, {}
    header = result = pending = selected = observation = None
    reads = 0
    members = None
    call_sites = False
    callers = {}
    pending_caller = None
    for raw in lines:
        checksum.update(raw)
        row = json.loads(raw)
        event = row.get("event") if isinstance(row, dict) else None
        if result is not None:
            raise ValueError("record after final result")
        if header is None:
            if not isinstance(row, dict):
                raise ValueError("missing header")
            call_sites = row.get("format") == "omnis-operands/3"
            extended = call_sites or row.get("format")=="omnis-operands/2"
            header = capture_header(row, row["format"] if extended else "omnis-operands/1")
            if extended: members=Members()
            elif member_path: raise ValueError("칸을 조회하려면 --members로 수집한 실행 기록이 필요합니다.")
        elif event == "site":
            add_site(sites, row)
        elif event == "caller" and call_sites:
            if (pending_caller is not None or pending is not None or integer(row,"returnEvent",1) != len(nodes)+1
                    or integer(row,"site") not in sites):
                raise ValueError("반환 사건과 호출 위치가 일치하지 않습니다.")
            pending_caller = (row["site"], integer(row,"pc"))
        elif pending_caller is not None and not isinstance(row,list):
            raise ValueError("호출 위치에 대응하는 반환 사건이 없습니다.")
        elif event == "layout" and members is not None and pending is None:
            members.layout(row)
        elif event == "file-read":
            check_read(row, sites)
            if pending is None or pending[0][:2] != (row["actor"], integer(row, "depth", 1)):
                raise ValueError("missing matching offset")
            reads += 1
            if reads == file_read:
                selected = pending[1]
                observation = {k: v for k, v in row.items() if k not in ("site", "event")}
                observation["site"] = row["site"]
            pending = None
        elif pending is not None:
            raise ValueError("offset without completed observation")
        elif event == "offset":
            key = place(row.get("place"))
            if key not in latest:
                raise ValueError("unknown offset input")
            pending = key, latest[key]
        elif event == "runtime-result":
            # A cancellation, exhausted budget or native file cleanup has no
            # user return instruction. A later wait explicitly ends here.
            latest[integer(row, "actor", 1), 0, 0] = None
        elif event == "result":
            if ((0, 0, 0) not in latest or integer(row, "operandDefinitions") != len(nodes)
                    or integer(row, "fileObservations") != reads or not isinstance(row.get("value"), str)):
                raise ValueError("incomplete terminal record")
            result = row
        elif isinstance(row, list) and len(row) in (6, 7):
            seq, kind, site, pc, dest, inputs = row[:6]
            if not isinstance(kind,str) or not isinstance(inputs,list): raise ValueError("invalid definition")
            structure=members is not None and kind in OPERATIONS
            if structure:
                valid=len(row)==7
            else:
                arity=(1,) if members is not None and kind=="iterator" else ARITY.get(kind,())
                valid=len(inputs) in arity and (len(row)==6 or isinstance(row[6],str))
            if (type(seq) is not int or seq != len(nodes) + 1
                    or type(site) is not int or site not in sites or type(pc) is not int or pc < -1
                    or not valid):
                raise ValueError("invalid definition")
            target = place(dest)
            sources = [place(loc) for loc in inputs]
            if call_sites:
                nested_return = kind=="return" and target[1]>0
                if nested_return != (pending_caller is not None):
                    raise ValueError("중첩 반환과 호출 위치가 일치하지 않습니다.")
                if nested_return:
                    if sources[0][:2] != (target[0], target[1]+1):
                        raise ValueError("반환을 받은 작업 또는 호출 깊이가 다릅니다.")
                    callers[seq] = pending_caller
                    pending_caller = None
            if any(loc not in latest for loc in sources):
                raise ValueError("reference has no observed producer")
            parents = [latest[loc] for loc in sources]
            actor, depth, _ = sources[0] if kind in ("argument", "return", "send") else target
            if None in parents:
                if kind != "wait":
                    raise ValueError("invalid reference to runtime result")
                kind, parents = "runtime-wait", []
            if structure:
                kind,parents=members.step(seq,kind,parents,row[6])
            elif members is not None:
                members.forward(seq,kind,parents,row[6] if len(row)==7 else None)
            nodes[seq] = [kind, site, pc, actor, depth, parents, *([] if structure else row[6:])]
            latest[target] = seq
        else:
            raise ValueError("unknown operand capture record")
    if result is None or (digest is not None and checksum.hexdigest() != digest):
        raise ValueError("기록이 끊겼거나 지정한 기록의 해시와 다릅니다.")
    root = event_id if event_id is not None else latest[0, 0, 0] if file_read is None else selected
    if event_id is not None and event_id not in nodes: raise ValueError("사건 번호가 이 기록에 없습니다.")
    if root is None:
        raise ValueError("선택한 읽기 순번이 없습니다.")

    trail=[]
    if member_path: root,trail=members.select(root,member_path)
    implicit=bool(trail and trail[-1]["state"]=="default-none")
    needed, todo = set(), [] if implicit else [root]
    while todo:
        seq = todo.pop()
        if seq not in needed:
            needed.add(seq)
            todo.extend(nodes[seq][5])
    references = {nodes[seq][1] for seq in needed}
    if call_sites:
        references.update(callers[k][0] for k in needed if k in callers)
    if observation is not None:
        references.add(observation["site"])
    packet = {"format": "omnis-operand-answer/2" if members is not None else "omnis-operand-answer/1",
              "artifactSha256": header["artifactSha256"], "captureSha256": checksum.hexdigest(),
              "root": root,
              "allDataOriginsTraced": all(nodes[k][0] not in ("boundary", "runtime-wait","member-boundary") for k in needed),
              "sites": {str(k): {s: sites[k][s] for s in ("unit", "path", "id") if s in sites[k]}
                        for k in sorted(references)},
              "columns": ["event", "kind", "site", "pc", "actor", "depth", "inputs", "optionalDetail"],
              "steps": [[k, *nodes[k]] for k in sorted(needed)]}
    if implicit:
        del packet["root"]
        site,pc,actor,depth=nodes[root][1:5]
        packet["implicitValue"]={"tag":"none","initializerEvent":root,"pc":pc,"actor":actor,"depth":depth,
                                 "statement":{k:sites[site][k] for k in ("unit","path","id") if k in sites[site]}}
    if "packageRevision" in header:
        packet["packageRevision"] = header["packageRevision"]
    if members is not None:
        packet["memberAccess"]={str(k):members.accesses[k] for k in sorted(needed) if k in members.accesses}
    if call_sites:
        packet["callers"]={str(k):{"site":callers[k][0],"pc":callers[k][1]} for k in sorted(needed) if k in callers}
    if trail: packet["selectedMembers"]=trail
    if event_id is not None: packet["selectedEvent"]=event_id
    if observation is None and not trail and event_id is None:
        packet["result"] = result["value"]
    elif observation is not None:
        packet["fileRead"] = {"occurrence": file_read, **observation}
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    target=parser.add_mutually_exclusive_group()
    target.add_argument("--file-read", type=int)
    target.add_argument("--event", type=event_number, help="이 기록에 속한 사건 주소를 펼칩니다.")
    parser.add_argument("--member",action="append",help="필드 이름, 목록 순번(첫 칸 1), 배열 오프셋(첫 칸 0). 중첩된 칸마다 지정합니다.")
    parser.add_argument("--sha256")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--constant-origin",type=Path,metavar="PACKAGE",help="선택한 칸이 직접 읽은 정수 상수의 주소를 검증합니다.")
    view.add_argument("--terms", action="store_true", help="파일 위치 계산에 쓰인 항과 연산만 펼칩니다.")
    view.add_argument("--named-terms", action="store_true", help="값, 사건 번호, 좌우 항을 이름 붙은 필드로 표시합니다.")
    view.add_argument("--event-refs", action="store_true", help="사건을 e번호로 표시합니다. 이 주소는 해당 실행 기록 안에서 유효합니다.")
    view.add_argument("--input", action="append", help="계산식에서 한 항을 고릅니다. 2.1은 오른쪽 식의 첫 항입니다.")
    args = parser.parse_args()
    try:
        with args.capture.open("rb") as stream:
            answer = explain(stream, file_read=args.file_read, digest=args.sha256,
                             event_id=args.event, member_path=args.member or ())
        if args.terms:
            answer = terms(answer)
        if args.constant_origin:
            answer = constant_origin(answer,args.constant_origin.read_bytes())
        if args.input:
            answer = select_inputs(answer,args.input)
        if args.named_terms or args.event_refs:
            answer = named_terms(answer,event_refs=args.event_refs)
        print(json.dumps(answer, ensure_ascii=False, separators=(",", ":")))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")

"""Resolve an explicit edit scope against checked binding identities in an ONS snapshot."""
import hashlib
import json
import subprocess


def value_flow(exe, package, uid):
    p=subprocess.run([exe,"value-flow",package,"--file-offset",uid],capture_output=True,timeout=45)
    if p.returncode:
        raise ValueError(p.stderr.decode("utf8").strip())
    return json.loads(p.stdout)


def operations(expr, kinds):
    if isinstance(expr,list):
        if expr and expr[0] in kinds:
            yield expr
        for child in expr:
            yield from operations(child,kinds)


def read_calls(expr):
    return operations(expr,("file.byte_at","file.read_chunk"))


def forwarded_origins(flow):
    """Only transparent forwarding permits edits at earlier declarations.
    Computations, unwrapping and function results remain available for review."""
    by_id={b["declaration"]["id"]:b for b in flow["bindings"]}
    pending=[flow["offset"][1]]
    seen=set()
    while pending:
        uid=pending.pop()
        if uid in seen:
            continue
        seen.add(uid)
        binding=by_id[uid]
        for origin in binding["origins"]:
            if origin["role"] not in ("initial","assignment","argument"):
                continue
            value=origin["expression"]
            if value[0]=="ref":
                pending.append(value[1])
            elif value[0]=="integer":
                yield binding["declaration"],origin


def matches(location,selector):
    return selector in (location["id"],location["path"])


def edit_options(flow):
    selected=flow["selected"]["path"]
    options=[]
    offset=flow["offset"]
    if offset[0]=="integer":
        options.append({"scope":"literal","row":selected})
    if offset[0]=="ref":
        options.append({"scope":"read","row":selected})
        for formal,origin in forwarded_origins(flow):
            path=origin["statement"]["path"]
            if origin["role"]=="argument":
                options.append({"scope":"argument","row":path,"call":origin["callIndex"],"formal":formal["path"]})
            else:
                options.append({"scope":"definition","row":path})
    return options


def choice_ticket(snapshot,statement,options):
    binding=json.dumps(["offset-choice/1",snapshot,statement,options],sort_keys=True,
                       ensure_ascii=False,separators=(",",":")).encode()
    return hashlib.sha256(binding).hexdigest()


def resolve_choice(choice,snapshot,statement,options):
    ticket,index=choice
    if (ticket!=choice_ticket(snapshot,statement,options) or type(index) is not int
            or not 0<=index<len(options)):
        raise ValueError("후보 목록의 지문과 0부터 시작하는 번호를 확인하세요.")
    return options[index]


def scope_choices(flow,source_rows):
    """Static places to inspect, with compact paths valid only in flow's revision."""
    selected=flow["selected"]["path"]
    options=edit_options(flow)
    rows={selected}
    for option in options:
        rows.add(option["row"])
        if "formal" in option:
            rows.add(option["formal"])
    for binding in flow["bindings"]:
        uses={u["statement"]["path"] for u in binding["uses"]}
        if len(uses)>1:
            rows.add(binding["declaration"]["path"])
            rows.update(uses)
    return {"statement":selected,"bindings":len(flow["bindings"]),"staticOptions":options,
            "sourceRows":[line for line in source_rows if line.split(" ",1)[0] in rows]}


def edit_plan(doc,node,operation,old,new,flow,*,use_here,definition,argument):
    calls=[call for expr in node["attributes"].values() for call in read_calls(expr)]
    kind="file.byte_at" if operation=="byte" else "file.read_chunk"
    if len(calls)!=1 or calls[0][0]!=kind:
        raise ValueError("한 문장에서 파일 읽기 한 곳을 선택해야 합니다.")
    offset=calls[0][2]
    uid=node["id"]
    if flow is None:
        if offset!=["integer",str(old)]:
            raise ValueError("위치가 직접 적힌 정수가 아닙니다. --origins로 출처를 조회하고 수정 범위를 선택하세요.")
        return "replace-int",[uid,str(old),str(new)],offset
    if flow["selected"]["id"]!=uid or flow["revision"]!=doc["revision"] or flow["offset"]!=offset:
        raise ValueError("출처를 조회한 선택과 판본이 달라졌습니다.")
    if offset[0]!="ref":
        raise ValueError("이 범위 선택은 위치가 정수 선언을 직접 읽을 때 적용할 수 있습니다.")
    if use_here:
        return "replace-read-int",[uid,str(flow["offsetReadIndex"]),offset[1],str(new)],offset
    options=[]
    for formal,origin in forwarded_origins(flow):
        site=origin["statement"]
        if definition is not None:
            if origin["role"] in ("initial","assignment") and matches(site,definition):
                options.append((formal,origin))
        elif (origin["role"]=="argument" and matches(site,argument[0]) and str(origin["callIndex"])==argument[1]
              and matches(formal,argument[2])):
            options.append((formal,origin))
    if len(options)!=1:
        raise ValueError("직접 전달된 출처 중에서 정수가 적힌 선언·대입 또는 호출 인자 한 곳을 선택하세요.")
    formal,origin=options[0]
    if origin["expression"]!=["integer",str(old)]:
        raise ValueError("선택한 출처의 정수와 실제 파일 끝에서 관찰한 위치가 다릅니다.")
    site=origin["statement"]["id"]
    target=next(n for n in doc["nodes"] if n["id"]==site)
    if definition is not None:
        atom=target["attributes"]["value"]
        command,args="replace-int",[site,str(old),str(new)]
    else:
        call_index=origin["callIndex"]
        calls=[c for expr in target["attributes"].values() for c in operations(expr,("call",))]
        atom=next(value for key,value in calls[call_index][2] if key==formal["id"])
        command,args="replace-arg-int",[site,str(call_index),formal["id"],str(old),str(new)]
    if atom!=origin["expression"]:
        raise ValueError("호출이나 선언의 정규 표현과 출처 조회가 다릅니다.")
    return command,args,atom

"""A projection of straight, reviewed field copies. Names never authorize an edit."""
import json
from pathlib import Path
import subprocess
from unicodedata import normalize
from history_selection import snapshot_maps
from write_selection import _rows, WriteReview
from member_selection import query_members,ask_choice

def field_identity(writes,revision,into,member,snapshot):
    nodes,parents=snapshot_maps(snapshot,revision)
    rows=_rows(writes,revision,into)
    owners=set()
    for row in rows:
        value=nodes[row.identity]["attributes"]["value"]
        if row.in_loop or row.role!="set" or value[0]!="record":
            raise ValueError("반복 밖에서 묶음 전체를 새로 대입한 곳만 지원합니다.")
        owners.add(value[1])
    if len(owners)!=1:raise ValueError("같은 종류의 묶음을 선택하세요.")
    fields=[v["id"] for v in nodes.values() if v["kind"]=="field" and
            parents[v["id"]]["id"] in owners and v["attributes"].get("name")==member]
    if len(fields)!=1:raise ValueError("묶음 칸을 한 곳으로 정할 수 없습니다.")
    return fields[0]

def endpoints(writes,links,revision,into,member,snapshot):
    """Only an unbranched chain through constant copies and one projection.
    Replaced siblings may be ignored only if their RHS never re-reads that field.
    All actual edits remain bound to a separately reviewed source statement."""
    nodes,parents=snapshot_maps(snapshot,revision)
    rows=_rows(writes,revision,into)
    field=field_identity(writes,revision,into,member,snapshot)
    if (links.get("field")!=field or links.get("revision")!=revision or links.get("analysis")!="possible"
        or links.get("owner")!=parents[field]["id"] or links.get("name")!=member
        or [r["statement"] for r in links["writes"]]!=[x.identity for x in rows]):
        raise ValueError("판본이나 칸, 대입 문장이 일치하지 않습니다.")
    block=parents[rows[0].identity]
    seq=[c["id"] for c in block["children"]]
    if block["kind"]!="function" or any(nodes[i]["kind"] not in ("input","output","const","var","set","return") for i in seq):
        raise ValueError("분기와 반복이 없는 함수만 요약합니다.")
    records=links["writes"]+links["copies"]
    by_id={r["statement"]:r for r in records}
    if len(by_id)!=len(records):raise ValueError("중복된 문장입니다.")
    visited=set();options={}
    for row in rows:
        sid=row.identity
        while True:
            if sid in visited or sid not in by_id or sid not in seq:
                raise ValueError("같은 곳으로 합쳐지거나 되풀이되는 경로입니다.")
            visited.add(sid)
            entry=by_id[sid]
            binding=nodes[sid]["attributes"].get("target",sid)
            if entry["onPath"] is not True or binding!=entry["binding"]:
                raise ValueError("확인한 대입 문장을 다시 조회하세요.")
            choices=[]
            for use in entry["uses"]:
                dest=use["statement"]
                if dest not in seq or seq.index(dest)<=seq.index(sid) or not use["routes"] or len(use["indices"])!=len(use["routes"]):
                    raise ValueError("앞뒤 순서나 읽기 정보가 올바르지 않습니다.")
                for role in use["routes"]:
                    if role=="carry":choices.append(use)
                    elif role not in ("replaced","other"):
                        raise ValueError("중간에 계산이나 별도 사용이 있습니다.")
            if len(choices)!=1:raise ValueError("이 칸을 받는 곳이 여러 곳이거나 없습니다.")
            edge=choices[0];dest=edge["statement"]
            child=nodes[dest]
            value=child["attributes"].get("value")
            if (edge.get("destination")!=dest or child["kind"]!="const" or not value
                or child["attributes"]["name"]!=edge.get("into")
                or any(nodes[i]["attributes"].get("target")==binding for i in seq[seq.index(sid)+1:seq.index(dest)])):
                raise ValueError("선택한 값을 그대로 받는 상수만 지원합니다.")
            if value==["field",["ref",binding],field]:
                name=edge["into"]
                if name in options or dest not in by_id or dest in visited:raise ValueError("받는 곳을 한 곳으로 정할 수 없습니다.")
                end=by_id[dest]
                if (end.get("binding")!=dest or end["onPath"] is not True or len(end["uses"])!=1 or
                    end["uses"][0]["kind"]!="return" or end["uses"][0]["routes"]!=["read"]):
                    raise ValueError("최종 반환 한 곳까지 확인할 수 없습니다.")
                final=end["uses"][0]["statement"]
                if final!=seq[-1] or nodes[final]["kind"]!="return":
                    raise ValueError("함수 끝에서 반환하는 값만 지원합니다.")
                returned=nodes[final]["attributes"]["value"]
                values=returned[2] if returned[0]=="list" else [returned]
                if values.count(["ref",dest])!=1:
                    raise ValueError("계산하지 않고 직접 반환하는 값만 지원합니다.")
                visited.add(dest);options[name]=(dest,row)
                break
            if value!=["ref",binding] and not (value[0]=="copy" and value[1]==["ref",binding]
                                             and all(k!=field for k,v in value[2])):
                raise ValueError("중간에 선택한 칸을 바꿨습니다.")
            sid=dest
    if visited!=set(by_id):raise ValueError("검토하지 않은 전달 위치가 남았습니다.")
    return options

def field_menu(names,member):
    return [{"번호":str(i),member+"가 전달되는 곳":name} for i,name in enumerate(names)]

def review_field(tool,package,revision,caller,owner,member,*,into,value,scope=None,destination_id=None,ask=None):
    """Optional synchronous responder receives no writable IDs. The reviewed
    endpoint and an independent WriteReview.confirmed are still required."""
    if scope!="statement" or destination_id is None:return None
    if type(value) is not int:raise ValueError("정수를 지정하세요.")
    into,member=normalize("NFC",into),normalize("NFC",member)
    query=(caller,"field",owner,member)
    package,filters,writes=query_members(tool,package,revision,query,None,None,"record",
                                        "--into",into,"--write","set","--writes")
    snapshot=package.read_bytes()
    field=field_identity(writes,revision,into,member,snapshot)
    ids=[r.identity for r in _rows(writes,revision,into)]
    links=json.loads(subprocess.check_output([tool,"uses-of",package,revision,"--field",field,*ids],timeout=60))
    choices=endpoints(writes,links,revision,into,member,snapshot)
    found=[row for dest,row in choices.values() if dest==destination_id]
    if len(found)!=1:raise ValueError("검토한 도착점 한 곳이 필요합니다.")
    if ask is not None:
        options={str(i):v for i,v in enumerate(choices.values())}
        selection=ask_choice(options,field_menu(choices,member),ask)
        if selection is None:return None
        if selection[0]!=destination_id:raise ValueError("선택한 번호와 확인한 도착점이 다릅니다.")
        if package.read_bytes()!=snapshot:raise ValueError("검토 중 원본이 달라졌습니다.")
    return WriteReview(Path(package),revision,query,filters,into,found[0],value)

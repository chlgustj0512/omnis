"""Validate and compare ordered native file observations from a single execution."""
from dataclasses import dataclass, field
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import re
import unicodedata

from file_sites import check_read
from wait_view import add_site, capture_header, integer


@dataclass(frozen=True)
class FileObservation:
    path: Path
    count: int
    digest: str
    replacements: dict = field(default_factory=dict, repr=False, compare=False)

    def events(self, stream):
        for index, item in enumerate(located(stream), 1):
            yield self.replacements.get(index, item)

    def compare(self, other):
        same=self.digest==other.digest and self.count==other.count
        answer={"state":"preserved" if same else "changed","beforeCount":self.count,"afterCount":other.count,
                "beforeSha256":self.digest,"afterSha256":other.digest}
        if not same:
            with self.path.open("rb") as a, other.path.open("rb") as b:
                for index,(left,right) in enumerate(zip_longest(self.events(a),other.events(b)),1):
                    if left is None or right is None or left["operation"]!=right["operation"]:
                        answer["firstDifference"]={"index":index,"before":left,"after":right}
                        break
        return answer


def hash_operation(digest, item):
    digest.update(json.dumps(item["operation"],sort_keys=True,separators=(",",":")).encode()+b"\n")


def order_width(before):
    if isinstance(before,list):
        return len(before)
    if isinstance(before,dict) and before.get("event")=="file-read" and "offset" not in before:
        ends = before.get("offsetRange")
        if (isinstance(ends,list) and len(ends)==2 and all(type(v) is int for v in ends)
                and 0<=ends[0]<ends[1]<2**63):
            return ends[1]-ends[0]+1
    raise ValueError("기준 사건 배열 또는 연속 읽기의 양끝 위치를 지정하세요.")


def order_guards(before):
    if isinstance(before,list):
        yield from before
    else:
        fields = {k:v for k,v in before.items() if k!="offsetRange"}
        first,last = before["offsetRange"]
        for offset in range(first,last+1):
            yield {**fields,"offset":offset}


def read_order_contract(path, revision, case_names):
    """Only the named input/windows may change. All omitted observations must match."""
    def unique(items):
        pairs = dict(items)
        if len(pairs) != len(items):
            raise ValueError("파일 순서 계약에 중복된 필드가 있습니다.")
        return pairs
    contract = json.loads(Path(path).read_text(encoding="utf-8-sig"),object_pairs_hook=unique)
    if (not isinstance(contract,dict) or set(contract)-{"format","baseRevision","primary","cases"}
            or contract.get("format")!="omnis-file-order/1" or contract.get("baseRevision")!=revision):
        raise ValueError("파일 순서 계약의 형식 또는 기준 판본이 다릅니다.")
    rules = {}
    if "primary" in contract:
        rules[None] = contract["primary"]
    cases = contract.get("cases",{})
    if not isinstance(cases,dict):
        raise ValueError("추가 입력의 순서 계약에는 시험 이름이 필요합니다.")
    for name,windows in cases.items():
        name = unicodedata.normalize("NFC",name)
        if name not in case_names or name in rules:
            raise ValueError("파일 순서 계약의 시험 이름이 다르거나 중복됩니다.")
        rules[name] = windows
    if not rules:
        raise ValueError("새 순서를 적용할 입력을 하나 이상 지정하세요.")
    for windows in rules.values():
        if not isinstance(windows,list) or not windows:
            raise ValueError("입력마다 재배열할 구간을 하나 이상 지정하세요.")
        end = 0
        for window in windows:
            if not isinstance(window,dict) or set(window)!={"at","before","order"}:
                raise ValueError("구간에는 at, before, order가 필요합니다.")
            start, guards, order = window["at"], window["before"], window["order"]
            width = order_width(guards)
            if type(start) is not int or start<=end or width<2:
                raise ValueError("구간은 사건 1번부터 순서대로 겹치지 않게 지정하세요.")
            if order!="reverse":
                if (not isinstance(order,list) or len(order)!=width or any(type(v) is not int for v in order)
                        or sorted(order)!=list(range(1,width+1)) or all(n==v for n,v in enumerate(order,1))):
                    raise ValueError("구간의 모든 순번을 한 번씩 사용해 새 순서를 지정하세요.")
            for guard in (guards if isinstance(guards,list) else [next(order_guards(guards))]):
                if (not isinstance(guard,dict) or guard.get("event") not in
                        ("file-open","file-receiver","file-move","file-read","file-close")
                        or any(type(value) not in (str,int) for value in guard.values())
                        or "pc" in guard or "site" in guard):
                    raise ValueError("원래 사건의 종류와 관측된 속성을 지정하세요.")
            end = start + width - 1
    return rules


def specified_order(observation, windows):
    """Permute complete baseline events, hashing all other events in their original slots."""
    pending = iter(windows)
    window = next(pending,None)
    digest = hashlib.sha256()
    replacements = {}
    with observation.path.open("rb") as stream:
        rows = enumerate(located(stream),1)
        for index,item in rows:
            if window is None or index!=window["at"]:
                hash_operation(digest,item)
                continue
            block = []
            for n,guard in enumerate(order_guards(window["before"])):
                if n:
                    _,item = next(rows,(None,None))
                if item is None or any(item["operation"].get(k)!=v for k,v in guard.items()):
                    raise ValueError(f"파일 순서 계약의 기준 사건 {index+n}번이 실행 기록과 다릅니다.")
                block.append(item)
            changed = False
            order = window["order"]
            for n,source in enumerate(range(len(block),0,-1) if order=="reverse" else order):
                desired = block[source-1]
                if block[n]["operation"]!=desired["operation"]:
                    replacements[index+n] = desired
                    changed = True
                hash_operation(digest,desired)
            if not changed:
                raise ValueError("해당 구간의 새 순서를 파일 동작으로 구별할 수 없습니다.")
            window = next(pending,None)
    if window is not None:
        raise ValueError("재배열할 구간이 기준 파일 동작 기록을 벗어납니다.")
    return FileObservation(observation.path,observation.count,digest.hexdigest(),replacements)


def located(lines):
    sites={}
    for line in lines:
        row=json.loads(line)
        if row["event"]=="site":
            add_site(sites,row)
        elif row["event"].startswith("file-"):
            yield location(row,sites)


def location(row,sites):
    detail={"operation":{k:v for k,v in row.items() if k not in ("site","pc")}}
    if "site" in row:
        source=sites[row["site"]]
        detail["statement"]={k:source[k] for k in ("unit","id","path") if k in source}
        detail["pc"]=row["pc"]
    return detail


def first_change(evidence):
    """Name the actual operations separately from the reader/ticket data."""
    if evidence["state"]=="preserved":
        return {"state":"preserved","events":evidence["beforeCount"]}
    diff=evidence["firstDifference"]
    a=(diff["before"] or {}).get("operation",{})
    b=(diff["after"] or {}).get("operation",{})
    absent={"state":"absent"}
    fields={k:[a.get(k,absent),b.get(k,absent)] for k in sorted(a.keys()|b.keys()) if k!="event" and a.get(k)!=b.get(k)}
    return {"state":"changed","beforeCount":evidence["beforeCount"],"afterCount":evidence["afterCount"],
            "firstIndex":diff["index"],"beforeAction":a.get("event","absent").removeprefix("file-"),
            "afterAction":b.get("event","absent").removeprefix("file-"),"changedFields":fields}


def read_observation(path,artifact,revision):
    digest=hashlib.sha256()
    sites,live={},{}
    count=reads=generation=0
    root=None
    with path.open("rb") as stream:
        header=capture_header(json.loads(stream.readline()),"omnis-file-effects/1")
        if header["artifactSha256"]!=artifact or header.get("packageRevision")!=revision:
            raise ValueError("파일 동작 기록과 정규 패키지의 판본이 다릅니다.")
        for line in stream:
            row=json.loads(line)
            if not isinstance(row,dict) or root is not None:
                raise ValueError("완료된 파일 동작 기록의 경계가 맞지 않습니다.")
            event=row.get("event")
            if event=="site":
                add_site(sites,row)
                continue
            if event=="result":
                if (live or integer(row,"fileEffects")!=count or integer(row,"fileObservations")!=reads
                        or not isinstance(row.get("root"),dict) or "type" not in row["root"]):
                    raise ValueError("파일 동작이나 반환값의 기록이 완결되지 않았습니다.")
                root=row["root"]
                continue
            if event not in ("file-read","file-open","file-close","file-receiver","file-move"):
                raise ValueError("알 수 없는 파일 동작입니다.")
            if event!="file-close":
                if integer(row,"site") not in sites:
                    raise ValueError("파일 동작의 문장을 찾을 수 없습니다.")
                integer(row,"pc")
                integer(row,"actor")
            state=row.get("state")
            if event=="file-read":
                check_read(row,sites)
                reader=integer(row,"reader",1)
                if ("offset" in row)==("invalidOffset" in row) or ("invalidOffset" in row and
                        not re.fullmatch(r"-?[0-9]+",str(row["invalidOffset"]))):
                    raise ValueError("파일 읽기에 요청한 위치가 불명확합니다.")
                if row.get("code")=="expired":
                    if reader>generation or any(r[1]==reader for r in live.values()):
                        raise ValueError("만료된 읽기표의 세대가 맞지 않습니다.")
                elif live.get(row["ticket"],())[:2]!=(row["grant"],reader):
                    raise ValueError("읽은 파일과 유효한 읽기표가 다릅니다.")
                reads+=1
            else:
                owner=integer(row,"owner")
                if state not in ("ok","error") or (state=="error")!=isinstance(row.get("code"),str):
                    raise ValueError("파일 동작의 성공·실패 상태가 맞지 않습니다.")
                if event=="file-open":
                    grant=integer(row,"grant",1)
                elif event=="file-move":
                    reader=integer(row,"reader",1)
                    dest=integer(row,"to",1)
                if event=="file-close":
                    ticket=integer(row,"ticket",1)
                    if live.pop(ticket,None)!=(integer(row,"grant",1),integer(row,"reader",1),owner):
                        raise ValueError("닫을 읽기표 또는 현재 소유 구역이 다릅니다.")
                elif state=="ok" and event in ("file-open","file-move"):
                    ticket=integer(row,"ticket",1)
                    new=integer(row,"nextReader",1)
                    if new!=generation+1 or not owner:
                        raise ValueError("발급한 읽기표의 세대와 순서가 맞지 않습니다.")
                    generation=new
                    if event=="file-open":
                        if ticket in live:
                            raise ValueError("같은 읽기표가 중복 발급됐습니다.")
                        live[ticket]=(grant,new,owner)
                    else:
                        if ticket not in live or live[ticket][1:]!=(reader,owner):
                            raise ValueError("인계할 읽기표가 현재 소유 구역에 없습니다.")
                        live[ticket]=(live[ticket][0],new,dest)
            hash_operation(digest,location(row,sites))
            count+=1
    if root is None:
        raise ValueError("파일 동작 기록이 도중에 끝났습니다.")
    return root, FileObservation(path,count,digest.hexdigest())

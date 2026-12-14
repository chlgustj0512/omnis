"""Make a verified candidate for a selected file offset and explicit edit scope."""
import argparse
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import subprocess
import tempfile

from file_sites import select_reads
from file_offset_sources import edit_options, edit_plan, resolve_choice, value_flow
from omnis_view import EXE


class AmbiguousInput(ValueError):
    def __init__(self, inputs):
        self.choices=sorted(inputs)
        choices=", ".join(map(str,self.choices))
        super().__init__(f"파일 끝을 읽은 입력이 여러 개입니다({choices}). 고칠 입력 순번을 --grant로 선택하세요.")


def emit_trace(exe, package, options, target, *, binding=None):
    args=["trace-files",package] if binding is None else ["trace-value",package,binding]
    with target.open("wb") as stream:
        proc=subprocess.run([exe,*args,*options],stdout=stream,stderr=subprocess.PIPE,timeout=90)
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf8").strip())


def target_counts(path,uid,grant,new,old):
    ends=at_new=other_offsets=0
    different_end=False
    sites=set()
    with path.open("rb") as stream:
        for line in stream:
            r=json.loads(line)
            if r["event"]=="site" and r.get("id")==uid:
                sites.add(r["site"])
            if r["event"]=="file-read" and r["site"] in sites and r.get("grant")==grant:
                ends+=r["state"]=="end"
                different_end |= r["state"]=="end" and r["offset"]!=old
                at_new+=r["state"]=="data" and r["offset"]==new
                other_offsets+=r.get("offset")!=old
    return ends,at_new,other_offsets,different_end


def site_events(path,uid):
    sites=set()
    with path.open("rb") as src:
        for raw in src:
            row=json.loads(raw)
            if row["event"]=="site" and row.get("id")==uid:
                sites.add(row["site"])
            elif row["event"]=="file-read" and row["site"] in sites:
                row.pop("depth",None)
                row.pop("site")
                yield row
            elif row["event"]=="result":
                yield {"event":"result","value":row["value"]}


def verify_observed_repair(before,after,uid,grant,new):
    for original,changed in zip_longest(site_events(before,uid),site_events(after,uid)):
        if original is None or changed is None or original["event"]!=changed["event"]:
            return False
        if original["event"]=="result":
            continue  # The caller separately checks the user-requested new output.
        if original["state"]=="end" and original.get("grant")==grant:
            original={**original,"state":"data","offset":new}
            if changed.pop("bytes",0)<=0: return False
        if original!=changed: return False
    return True


def observed_definition(exe,package,options,original,watch,uid,grant,flow):
    from value_history import history
    if flow["offset"][0]!="ref":
        raise ValueError("직접 읽은 변수의 대입만 선택할 수 있습니다.")
    emit_trace(exe,package,options,watch,binding=flow["offset"][1])
    with watch.open("rb") as stream:
        evidence=history(stream,at=uid,file_state="end",grant=grant)
    if (evidence.get("packageRevision")!=flow["revision"] or evidence.get("declarationId")!=flow["offset"][1]
            or not evidence["matched"] or any(a!=b for a,b in zip_longest(site_events(original,uid),site_events(watch,uid)))):
        raise ValueError("대입 관찰과 원래 실행의 파일 읽기가 일치하지 않습니다.")
    writers={(g["first"]["writer"]["role"],g["first"]["writer"].get("id")) for g in evidence["groups"]}
    if len(writers)!=1:
        raise ValueError("파일 끝으로 이어진 대입이 여러 곳입니다. 고칠 범위를 선택하세요.")
    role,writer=writers.pop()
    if role!="write" or not writer:
        raise ValueError("값이 호출 인자·외부 입력·반복 원소에서 왔습니다. 출처와 범위를 확인하세요.")
    return writer,evidence


def repair(capture, package, destination, grant, new, expected, options, *, digest=None, statement=None,
           use_here=False,definition=None,argument=None,choice=None,from_write=False,exe=EXE):
    if sum((bool(use_here),definition is not None,argument is not None,choice is not None,bool(from_write)))>1:
        raise ValueError("한 번에 한 가지 수정 범위를 선택하세요.")
    if argument is not None and (not isinstance(argument,(tuple,list)) or len(argument)!=3):
        raise ValueError("호출 문장, 호출 순번, 입력 선언을 함께 지정하세요.")
    if grant is not None and (type(grant) is not int or grant<1):
        raise ValueError("choose a positive input number")
    if package.resolve()==destination.resolve() or capture.resolve()==destination.resolve():
        raise ValueError("choose a separate candidate file")
    if type(new) is not int or not 0<=new<2**63:
        raise ValueError("the new offset must fit a nonnegative signed 64-bit integer")
    with capture.open("rb") as stream:
        packet=select_reads(stream,"all",expected_digest=digest)
    source=package.read_bytes()
    if hashlib.sha256(source).hexdigest()!=packet["artifactSha256"]:
        raise ValueError("program file changed")
    if "packageRevision" not in packet:
        raise ValueError("capture the canonical ONS package to edit it")
    doc=json.loads(source)
    revision=doc["revision"]
    if packet["packageRevision"]!=revision:
        raise ValueError("package revision mismatch")
    ends=[x for x in packet["matches"] if x["state"]=="end" and (grant is None or x.get("grant")==grant)]
    if not ends:
        raise ValueError("선택한 범위에서 파일 끝이 관찰된 문장이 없습니다.")
    if grant is None:
        inputs={x["grant"] for x in ends}
        if len(inputs)!=1:
            raise AmbiguousInput(inputs)
        grant=inputs.pop()
    targets={(x["statement"].get("id"),x["pc"],x["operation"]) for x in ends}
    if len(targets)!=1:
        raise ValueError("이 입력에서 여러 읽기 명령이 파일 끝에 닿았습니다. 원문 위치를 펼쳐 확인하세요.")
    uid,_,operation=targets.pop()
    if statement is not None and not all(statement in (uid,x["statement"]["path"]) for x in ends):
        raise ValueError("proposed statement does not match the observed read")
    node=next((n for n in doc["nodes"] if n["id"]==uid),None)
    if node is None:
        raise ValueError("missing stable statement ID")
    old=ends[0]["firstOffset"]
    if old==new or any(x["firstOffset"]!=old or x["lastOffset"]!=old for x in ends):
        raise ValueError("선택한 파일 끝의 위치와 새 위치를 확인하세요.")
    with tempfile.TemporaryDirectory() as folder:
        work=Path(folder)
        frozen=work/"original.ons"
        frozen.write_bytes(source)
        replay=work/"check.jsonl"
        emit_trace(exe,frozen,options,replay)
        with replay.open("rb") as stream:
            if hashlib.file_digest(stream,"sha256").hexdigest()!=packet["captureSha256"]:
                raise ValueError("the supplied execution did not reproduce the capture")
        before_end,before_data,varying,different_end=target_counts(replay,uid,grant,new,old)
        if different_end:
            raise ValueError("여러 위치에서 파일 끝이 관찰되어 고칠 위치를 하나로 정할 수 없습니다.")
        scoped=bool(use_here or from_write) or definition is not None or argument is not None or choice is not None
        flow=value_flow(exe,frozen,uid) if scoped else None
        if from_write:
            definition,evidence=observed_definition(exe,frozen,options,replay,work/"watch.jsonl",uid,grant,flow)
        if choice is not None:
            pick=resolve_choice(choice,packet["captureSha256"],flow["selected"]["path"],edit_options(flow))
            use_here=pick["scope"]=="read"
            if pick["scope"]=="argument":
                argument=(pick["row"],str(pick["call"]),pick["formal"])
            elif pick["scope"]=="definition":
                definition=pick["row"]
            elif pick["scope"]=="literal":
                flow=None
        if definition is None and argument is None and any(x["statement"].get("id")==uid and x.get("grant")!=grant for x in packet["matches"]):
            raise ValueError("같은 문장이 다른 입력이나 식별되지 않은 읽기표에도 사용됐습니다. 사용처를 확인하세요.")
        if use_here and varying:
            raise ValueError("이 문장이 실행 중 여러 위치를 읽었습니다. 한 정수로 고정하기 전에 호출·선언을 선택하세요.")
        command,change,atom=edit_plan(doc,node,operation,old,new,flow,use_here=use_here,definition=definition,argument=argument)
        def replace(original,target):
            proc=subprocess.run([exe,command,original,revision,target,*change],capture_output=True,timeout=45)
            if proc.returncode:
                raise ValueError(proc.stderr.decode("utf8").strip())
            return proc.stdout.decode("utf8").strip()
        candidate=work/"candidate.ons"
        new_revision=replace(frozen,candidate)
        verified=candidate.read_bytes()
        atom[:]=["integer",str(new)]
        doc["revision"]=new_revision
        if new_revision==revision or json.loads(verified)!=doc:
            raise ValueError("unexpected structural change")
        candidate_trace=work/"candidate.jsonl"
        emit_trace(exe,candidate,options,candidate_trace)
        with candidate_trace.open("rb") as stream:
            after=select_reads(stream,"data",grant=grant,include_result=True)
        after_end,after_data,_,_=target_counts(candidate_trace,uid,grant,new,old)
        if (after["result"]!=expected or after.get("packageRevision")!=new_revision or not before_end
                or after_end or after_data<=before_data):
            raise ValueError("candidate did not deliver data at the requested position and expected output")
        if from_write and not verify_observed_repair(replay,candidate_trace,uid,grant,new):
            raise ValueError("대상 문장의 읽기 순서 또는 횟수가 달라졌습니다. 각 파일 끝이 새 위치에서 데이터가 되었는지 확인하세요.")
        if package.read_bytes()!=source or replace(package,destination)!=new_revision or destination.read_bytes()!=verified:
            raise ValueError("publication source or candidate changed")
    receipt={"revision":new_revision,"statement":uid,"base":revision,"grant":grant,"old":old,
             "new":new,"verifiedOutput":expected}
    if scoped:
        receipt.update(editCommand=command,editedStatement=change[0])
    if from_write:
        receipt.update(watchSha256=evidence["captureSha256"],observedEnds=evidence["matched"])
    return receipt


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("capture","package","candidate"):
        p.add_argument(name,type=Path)
    p.add_argument("--grant",type=int,help="select an input when several inputs reached EOF")
    p.add_argument("--new",type=int,required=True)
    p.add_argument("--expect-output",required=True)
    p.add_argument("--read-file",type=Path,action="append",required=True)
    p.add_argument("--entry")
    p.add_argument("--chunk-bytes",type=int)
    p.add_argument("--channel-bytes",type=int)
    p.add_argument("--sha256")
    p.add_argument("--statement",help="also require the observed statement to match this UUID or path")
    scope=p.add_mutually_exclusive_group()
    scope.add_argument("--use-here",action="store_true",help="replace only this offset's read of an integer binding")
    scope.add_argument("--definition",help="change the selected literal initializer or assignment")
    scope.add_argument("--observed-definition",action="store_true",help="change the literal write that actually supplied every selected EOF")
    scope.add_argument("--argument",nargs=3,metavar=("STATEMENT","CALL_INDEX","INPUT"),help="change one caller's literal argument")
    scope.add_argument("--choice",nargs=2,metavar=("CHOICE_SET","INDEX"),help="select a zero-based candidate from --choices")
    args=p.parse_args()
    options=[args.entry] if args.entry else []
    for k in ("chunk","channel"):
        n=getattr(args,k+"_bytes")
        if n is not None: options.extend(["--"+k+"-bytes",str(n)])
    for path in args.read_file: options.extend(["--read-file",path])
    try:
        result=repair(args.capture,args.package,args.candidate,args.grant,args.new,args.expect_output,options,
                      digest=args.sha256,statement=args.statement,use_here=args.use_here,definition=args.definition,argument=args.argument,
                      choice=(args.choice[0],int(args.choice[1])) if args.choice else None,from_write=args.observed_definition)
    except (ValueError,OSError,subprocess.TimeoutExpired) as err:
        p.exit(2,str(err)+"\n")
    print(json.dumps(result,ensure_ascii=False,separators=(",",":")))

"""Review checked operators and their direct referrers, then rename one owner."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
import unicodedata

from operator_owners import ROOT, numbered_menu, run, signature_menu, type_key
from omnis_view import parse_reply


def encoded(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True)


def qualified(location):
    return "::".join(filter(None,(location.get("module"),location["name"])))


def parse_move(move):
    if type(move) is not str:
        raise ValueError("E_MOVE")
    if move=="stop": return {"stop":True}
    verb,sep,arg=move.partition(" ")
    if sep and verb=="pick": return {"pick":arg}
    if sep and verb=="open" and arg.isascii() and arg.isdecimal() and len(arg)<9 and str(int(arg))==arg:
        return {"open":int(arg)}
    raise ValueError("E_MOVE")


class OperatorReview:
    """Row and child addresses only exist inside the opened revision and window."""
    def __init__(self,revision,rows,referrers,rename,domain,new_name):
        self.revision,self.referrers,self.rename=revision,referrers,rename
        self.new_name=new_name
        groups=defaultdict(dict)
        for uid,name,op,inputs,result in rows:
            groups[encoded([op,inputs,result])][uid]=name
        menu=signature_menu(((uid,op,inputs,result) for uid,_,op,inputs,result in rows),revision,widths=True)
        self.entries=numbered_menu(menu)["entries"]
        self.owners=[]
        for _,op,inputs,result,_ in self.entries:
            group=groups[encoded([op,inputs,result])]
            self.owners.append(sorted(group.items(),key=lambda item:(item[1],item[0])))
        stamp=["operator-referrers/1",domain,menu["window"],self.owners,new_name]
        self.window=sha256(encoded(stamp).encode()).hexdigest()
        self.visible=set()

    def expand(self,indices):
        ids=list(dict.fromkeys(uid for i in indices for uid,_ in self.owners[i]))
        refs=self.referrers(ids)
        details={}
        for i in indices:
            details[str(i)]=[[f"{i}.{j}",name,sorted(refs[uid].values())] for j,(uid,name) in enumerate(self.owners[i])]
        self.visible.update(indices)
        return details

    def view(self,eager=False):
        result={"window":self.window,"entries":self.entries}
        if eager:
            result["details"]=self.expand(range(len(self.entries)))
        return result

    def available_moves(self):
        moves=["stop"]
        entry_names={"main","주함수"}
        for i,group in enumerate(self.owners):
            if i not in self.visible: moves.append(f"open {i}")
            for j,(_,name) in enumerate(group):
                if "::" not in name and name!=self.new_name and (name in entry_names or self.new_name in entry_names):
                    continue
                if len(group)==1: moves.append(f"pick {i}")
                elif i in self.visible: moves.append(f"pick {i}.{j}")
        return moves

    def act(self,window,action):
        if window!=self.window:
            raise ValueError("E_WINDOW")
        if isinstance(action,str): action=parse_move(action)
        if type(action) is not dict or len(action)!=1:
            raise ValueError("E_ACTION")
        if "open" in action:
            i=action["open"]
            if type(i) is not int or not 0<=i<len(self.entries):
                raise ValueError("E_ROW")
            return {"details":self.expand([i])}
        if "via" in action:
            selector=action["via"]
            if type(selector) is not dict or set(selector)!={"row","referrer"}:
                raise ValueError("E_SELECTOR")
            i,label=selector["row"],selector["referrer"]
            if type(i) is not int or not 0<=i<len(self.entries) or type(label) is not str or not label:
                raise ValueError("E_SELECTOR")
            label=unicodedata.normalize("NFC",label)
            ids=[uid for uid,_ in self.owners[i]]
            refs=self.referrers(ids)
            matches=[uid for uid in ids if label in refs[uid].values()]
            origins={origin for uid in matches for origin,name in refs[uid].items() if name==label}
            if len(matches)!=1 or len(origins)!=1:
                return {"status":"ambiguous" if matches else "missing","count":len(matches),"referrers":len(origins)}
            return self.rename(matches[0])
        if action.get("stop") is True:
            return {"status":"stopped"}
        address=action.get("pick")
        if not isinstance(address,str):
            raise ValueError("E_ADDRESS")
        parts=address.split(".")
        if len(parts)>2 or any(not s.isascii() or not s.isdecimal() or len(s)>8 or
                               (len(s)>1 and s[0]=="0") for s in parts):
            raise ValueError("E_ADDRESS")
        i=int(parts[0])
        if i>=len(self.entries):
            raise ValueError("E_ROW")
        if len(parts)==1:
            if len(self.owners[i])!=1:
                raise ValueError("E_AMBIGUOUS")
            j=0
        else:
            j=int(parts[1])
            if i not in self.visible or j>=len(self.owners[i]):
                raise ValueError("E_UNSEEN_OWNER")
        uid,_=self.owners[i][j]
        return self.rename(uid)


def package_review(exe,package,name,destination):
    if destination.resolve()==package.resolve():
        raise ValueError("후보에는 원본과 다른 경로를 지정하세요.")
    report=json.loads(run([exe,"operators",package]))
    revision=report["revision"]
    if not revision:
        raise ValueError("정규 패키지(.ons)가 필요합니다.")
    rows=[(r["function"]["id"],qualified(r["function"]),r["op"],
           [type_key(v) for v in r["operands"]],type_key(r)) for r in report["operators"]]

    def referrers(ids):
        found={}
        # Bound each Windows command line even when a module has many owners.
        for start in range(0,len(ids),128):
            group=ids[start:start+128]
            facts=json.loads(run([exe,"referrers",package,revision,*group]))
            if facts["revision"]!=revision or [r["id"] for r in facts["targets"]]!=group:
                raise ValueError("E_REVISION")
            for row in facts["targets"]:
                found[row["id"]]={n["id"]:qualified(n) for n in row["referrers"]}
        return found

    def rename(uid):
        candidate=run([exe,"patch",package,revision,destination,uid,"name",name]).decode().strip()
        return {"status":"renamed","id":uid,"revision":candidate}

    return OperatorReview(revision,rows,referrers,rename,"omnis",name)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("package",type=Path)
    p.add_argument("--rename",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--exe",type=Path,default=ROOT/"build/standalone/omnis-build.exe")
    p.add_argument("--eager",action="store_true",help="모든 소유 함수와 직접 참조 선언을 함께 열기")
    p.add_argument("--moves",action="store_true",help="현재 창에서 바로 쓸 수 있는 열기·선택·보류 표기를 반환")
    args=p.parse_args()
    try:
        review=package_review(args.exe,args.package,args.rename,args.out)
        first=review.view(args.eager)
        if args.moves: first["moves"]=review.available_moves()
        print(encoded(first),flush=True)
        for line in sys.stdin:
            try:
                envelope=parse_reply(line)
                if not isinstance(envelope,dict) or set(envelope)!={"window","action"}:
                    raise ValueError("E_ENVELOPE")
                receipt=review.act(envelope["window"],envelope["action"])
            except ValueError as exc:
                receipt={"error":str(exc)}
            if args.moves and "status" not in receipt: receipt["moves"]=review.available_moves()
            print(encoded(receipt),flush=True)
            if "status" in receipt:
                break
    except (OSError,ValueError) as exc:
        p.exit(2,str(exc)+"\n")


if __name__=="__main__":
    main()

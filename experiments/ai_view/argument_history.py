"""Read-only projections of local, completed input edits. No command execution or approval."""
from dataclasses import dataclass
from launch_edit import check,digest,parse
import json

def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True,allow_nan=False)

RULE=("행 번호는 1부터. changes는 해당 plan-args 행의 파일·판본 뒤 변경 전부, "
      "args는 해당 edit-args 행의 명령명 뒤 전부를 그대로 사용.")

def transpose(rows,pack):
    check(type(rows) is list and 4<=len(rows) and (len(rows)-1)%3==0)
    for i,row in enumerate(rows):
        check(type(row) is dict and set(row)=={"command","result"} and type(row["result"]) is str)
        cmd=row["command"]
        check(type(cmd) is list and cmd)
        if i==len(rows)-1:
            check(cmd[0]=="build" and len(cmd)==3 and all(type(x) is str for x in cmd))
            continue
        check(cmd[0]==("plan-args","edit-args","verify-args")[i%3])
        if i%3==0:
            check(len(cmd)>=10 and (len(cmd)-3)%7==0 and all(type(x) is str for x in cmd))
            plan=cmd
        elif i%3==1:
            check(len(cmd)>=6 and cmd[1:3]==plan[1:3] and all(type(x) is str for x in cmd[:5]))
            ref=[{"changes":i}]
            if pack:
                check(cmd[5:]==plan[3:])
                edit=cmd[:]
                cmd[5:]=ref
            else:
                check(encode(cmd[5:])==encode(ref))
                cmd[5:]=plan[3:]
                edit=cmd
        else:
            ref=[{"args":i}]
            if pack:
                check(cmd[1:]==edit[1:])
                cmd[1:]=ref
            else:
                check(encode(cmd[1:])==encode(ref))
                cmd[1:]=edit[1:]
    return rows

def shrink(raw,pin):
    check(type(raw) is str and digest(raw.encode())==pin)
    rows=parse(raw)
    check(encode(rows)==raw)
    return encode(dict(rule=RULE,rows=transpose(rows,True)))

def expand(raw,pin):
    check(type(raw) is str)
    v=parse(raw)
    check(type(v) is dict and set(v)=={"rows","rule"} and v["rule"]==RULE)
    restored=encode(transpose(v["rows"],False))
    check(digest(restored.encode())==pin)
    return restored

# The menu only supports selecting a subset of one completed batch by index.
# The caller must keep the original checked record, trusted pin and full UI review.
COLUMNS=("번호","왼쪽","오른쪽","함수","동작","기준","순번","입력","종류","이전","이후")
@dataclass(frozen=True)
class BatchView:
    raw:str
    pin:str

    def card(self):
        check(expand(shrink(self.raw,self.pin),self.pin)==self.raw)
        rows=parse(self.raw)
        check(len(rows)==4)
        p=parse(rows[0]["result"])
        check(p["ticket"]==rows[1]["command"][4])
        plan=p["plan"]
        check(plan["format"]=="omnis-arguments/1" and plan["scope"]=="all-executions")
        check(plan["revision"]==rows[0]["command"][2])
        check(1<=len(plan["changes"])<=4 and len(rows[0]["command"])==3+7*len(plan["changes"]))
        check(parse(rows[2]["result"])==dict(verified=True,revision=rows[1]["result"],count=len(plan["changes"])))
        return plan

    def panel(self,grouped):
        plan=self.card()
        rows=[]
        for n,r in enumerate(plan["changes"],1):
            a=r["input"]
            rows.append([n,r["left"],r["right"],r["target"]["name"],r["operation"],r["by"],r["n"],
                         a["name"],a["kind"],a["value"],r["after"]])
        shared=dict(key=self.pin,scope=plan["scope"])
        if grouped:return dict(**shared,fields=list(COLUMNS),rows=rows)
        return dict(**shared,rows=[dict(zip(COLUMNS,row,strict=True)) for row in rows])

    def suggest(self,*,key,reply):
        check(key==self.pin and type(reply) is str and len(reply)<=512)
        a=parse(reply)
        check(type(a) is dict and set(a)=={"pick"} and type(a["pick"]) is str)
        v=a["pick"]
        changes=self.card()["changes"]
        if v=="0":return ()
        check(v and all(s in "1234" for s in v) and "".join(sorted(set(v)))==v)
        check(int(v[-1])<=len(changes))
        return tuple(int(s) for s in v)

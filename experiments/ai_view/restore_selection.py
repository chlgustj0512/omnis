"""Read-only proposal for the native diff-args menu. Only a separate UI can approve it."""
from dataclasses import dataclass
from launch_edit import check,digest,parse

@dataclass(frozen=True)
class RestoreSelection:
    raw:str
    key:str

    def rows(self):
        check(type(self.raw) is str and digest(self.raw.encode())==self.key)
        document=parse(self.raw)
        check(document["format"]=="omnis-argument-diff/1" and document["scope"]=="all-executions")
        changes=document["changes"]
        check(type(changes) is list and bool(changes))
        for i,r in enumerate(changes,1):
            check(type(r["number"]) is int and r["number"]==i)
        return changes

    def panel(self):
        rows=self.rows()
        return dict(key=self.key,scope="all-executions",rows=[dict(
            번호=r["number"],왼쪽=r["left"],오른쪽=r["right"],함수=r["target"]["name"],
            동작=r["operation"],입력=r["input"]["name"],종류=r["input"]["kind"],
            현재=r["input"]["value"],복구=r["restore"]) for r in rows])

    def schema(self):
        keys=[str(row["number"]) for row in self.rows()]
        return {"type":"object","properties":{k:{"type":"boolean"} for k in keys},
                "required":keys,"additionalProperties":False}

    def propose(self,key,answer):
        check(type(key) is str and key==self.key and type(answer) is str)
        valid=self.schema()["required"]
        check(len(answer)<=max(512,32*len(valid)))
        data=parse(answer)
        check(type(data) is dict and data.keys()==set(valid))
        check(all(type(val) is bool for val in data.values()))
        return tuple(int(k) for k in valid if data[k])

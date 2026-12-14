"""Offer only the requested number of changes, plus an unconditional stop.
The count comes from an explicit UI input. Never infer it from free text.
"""
from dataclasses import dataclass
from itertools import combinations
from restore_selection import RestoreSelection, check, parse

@dataclass(frozen=True)
class CountView:
    panel: RestoreSelection
    count: int

    def choices(self):
        n=len(self.panel.rows())
        check(type(self.count) is int and 1<=self.count<=4 and 1<=n<=4)
        return ["0"]+["".join(map(str,s)) for s in combinations(range(1,n+1),self.count)]

    def schema(self):
        return {"type":"object","properties":{"pick":{"type":"string","enum":self.choices()}},
                "required":["pick"],"additionalProperties":False}

    def propose(self,live_key,live_count,answer):
        check(type(live_key) is str and live_key==self.panel.key)
        check(type(live_count) is int and live_count==self.count)
        check(type(answer) is str and len(answer)<512)
        item=parse(answer)
        check(type(item) is dict and set(item)=={"pick"})
        pick=item["pick"]
        check(type(pick) is str and pick in self.choices())
        return () if pick=="0" else tuple(map(int,pick))

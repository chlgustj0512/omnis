"""Local editor view. The untrusted response can propose a query, never confirm it."""
from dataclasses import dataclass
import json
from launch_edit import check,digest,parse
from slot_query import locate

@dataclass(frozen=True)
class Review:
    views:tuple
    key:str
    reply:str

    def preview(self):
        slot=locate(self.views,key=self.key,reply=self.reply)
        fields=parse(self.reply)
        by,n=fields["by"],fields["n"]
        menu=self.views[0].menu()
        if by=="보류":
            reason="보류 요청";count=None
        elif by in ("왼쪽","오른쪽"):
            reason="한 곳" if slot else "순서 범위 밖";count=int(bool(slot))
        else:
            col=menu["fields"].index(by)
            count=sum(row[col]==n for row in menu["rows"])
            reason="한 곳" if count==1 else "여러 곳" if count else "일치 없음"
            check(bool(slot)==(count==1))
        card=dict(by=by,n=n,total=len(self.views),matches=count,reason=reason)
        if slot:
            site=self.views[slot-1].preview()
            # One review key replaces the previous site key in the display.
            # Two queries that resolve to the same site must remain distinct.
            ticket=["omnis-slot-intent/1",self.key,site["key"],by,n]
            card["site"]={**site,"key":digest(json.dumps(ticket,separators=(",",":")).encode())}
        return card

    def confirm(self,*,by,n,key,**approval):
        """Only the trusted UI supplies these fields after separate human review."""
        card=self.preview()
        check("site" in card and type(by) is str and type(n) is int and type(key) is str)
        check((by,n,key)==(card["by"],card["n"],card["site"]["key"]))
        view=self.views[card["site"]["slot"]-1]
        return view.confirm(key=view.key,**approval)

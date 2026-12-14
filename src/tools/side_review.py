"""A reversible regrouping of an already checked public preview. No tool gets the grader."""
from diagnostic_review import DiagnosticReview
from omnis_values import Reject

COLUMNS=["입력","이전","이후","판정"]

def require(test):
    if not test:raise Reject("E_PREVIEW")

def by_function(view,baseline):
    """Match the two ordered sublists against the original, immutable input order.
    The pinned id is the group key. Display labels never select an edit.
    """
    try:
        changed,kept=view["바뀜"],view["유지"]
        groups,owners={},{}
        seen=set()
        a=b=0
        for item in baseline["results"]:
            key,entry,args,old=(item[k] for k in ("id","entry","args","before"))
            require(isinstance(entry,str) and isinstance(key,str) and isinstance(args,list))
            require(owners.setdefault(entry,key)==key)
            group=groups.setdefault(key,{"기능":entry,"결과":[]})
            require(group["기능"]==entry)
            diff=a<len(changed) and changed[a][:3]==[entry,args,old]
            same=b<len(kept) and kept[b]==[entry,args]
            require(diff!=same)
            if diff:
                require(len(changed[a])==4)
                new=changed[a][3]
                seen.add(key)
                a+=1
            else:
                new=old
                b+=1
            group["결과"].append([args,old,new,"변경" if diff else "유지"])
        require(a==len(changed)==view["바뀐예시수"] and b==len(kept))
        require(len(seen)==view["바뀐기능수"] and len(groups)==baseline["entries"])
        return {**{k:v for k,v in view.items() if k not in ("바뀜","유지")},
                "열":COLUMNS.copy(),"기능별":list(groups.values())}
    except (KeyError,IndexError,TypeError,ValueError) as exc:
        raise Reject("E_PREVIEW") from exc

class SideReview(DiagnosticReview):
    def __init__(self,*args,grouped=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.grouped=grouped

    def act(self,action):
        view=super().act(action)
        if self.grouped and action["tool"]=="edit" and "error" not in view:
            try:
                return by_function(view,self.engine.first)
            except Reject:
                # Unreadable proposals never retain their apply permission.
                self.pending=None
                raise
        return view

"""Read-only prototype for a trusted, explicit choice of precondition.

The editor owns the request, the chosen mode, and the session. A client may
return one opaque selection key and a new integer only. No inference or save.
"""
from hashlib import sha256
from pathlib import Path
import json
import secrets

HERE=Path(__file__).resolve().parent
IMAGE=HERE/"변경결속.obc"
IMAGE_HASH="8216b78871dbc6c0eabf2d791974ecf7ab4075f6f4cbe93e0da90999a618f6d9"
REVIEWED=object()  # host UI only. No default and no conversion from missing data.

def valid(n):
    return type(n) is int and n.bit_length()<=4096

def wire(item):
    return json.dumps(item,ensure_ascii=False,sort_keys=True,separators=(",",":"))

def snapshot(app):
    return wire([app.session,app.offer_session,app.initial,app.request_text,app.selected,
                 app.refs,app.events,list(map(str,app.inputs)),list(map(str,app.args))])

class Choices:
    def __init__(self,app,request,prior,reader):
        if app.closed or app.events or app.refs or app.session:
            raise ValueError("E_FRESH")
        if prior is not REVIEWED and not valid(prior):
            raise ValueError("E_PRECONDITION")
        self._required=() if prior is REVIEWED else (prior,)
        self._app=app
        self._targets={}
        self.rows=[]
        self.question=None
        policy=reader.inspect(request)
        if policy["code"]==4 or policy["question"]:
            self.question=policy["question"] or "변경 시점을 먼저 확인하세요."
            app.closed=True
            return
        app.request_text=request
        reply=app.accept(dict(tool="list"),app.tools())
        if "편집후보" not in reply:
            app.closed=True
            if "확인필요" not in reply:raise ValueError("E_LIST")
            self.question=reply["확인필요"]
            return
        if not app.session or app.offer_session!=app.session or app.initial!=app.hashes():
            raise ValueError("E_SNAPSHOT")
        if tuple(r["target"] for r in reply["편집후보"])!=app.selected:
            raise ValueError("E_LIST")
        self._before=snapshot(app)
        for item in reply["편집후보"]:
            key=item["target"]
            r=app.refs[key]
            if (r["moreValues"] or r["length"]!=len(r["values"]) or
                    item["함수"]!=r["alias"]+"::"+r["function"] or
                    list(map(str,item["values"]))!=r["values"]):
                raise ValueError("E_VALUES")
            for at,value in enumerate(item["values"],1):
                if not valid(value):raise ValueError("E_INTEGER")
                ticket=secrets.token_hex(12)
                if ticket in self._targets:raise ValueError("E_DUPLICATE")
                self._targets[ticket]=(key,at)
                self.rows.append(dict(key=ticket,function=item["함수"],at=at,
                                      value=value,callers=item["직접호출자"]))
        if not self.rows:raise ValueError("E_EMPTY")

    def propose(self,key,new):
        app=self._app
        # A lookup is consumed even on refusal. Re-open after reviewing any discrepancy.
        targets,self._targets=self._targets,{}
        if type(key) is not str or key not in targets or app.closed:
            raise ValueError("E_SELECTION")
        if not valid(new):raise ValueError("E_INTEGER")
        target,at=targets[key]
        def fresh():
            if (snapshot(app)!=self._before or app.initial!=app.hashes()
                    or target not in app.selected or app.offer_session!=app.session):
                raise ValueError("E_SNAPSHOT")
        fresh()
        if sha256(IMAGE.read_bytes()).hexdigest()!=IMAGE_HASH:raise ValueError("E_IMAGE")
        values=list(map(int,app.refs[target]["values"]))
        args=[]
        for x in (values,at,self._required,new):args.extend(["--arg",wire(x)])
        if sum(len(v) for v in args)>20000:raise ValueError("E_VALUES")
        checked=app.native("run",IMAGE,"변경결속::대조",*args)
        fresh()
        if checked==[2]:raise ValueError("E_PRECONDITION")
        if checked==[3]:raise ValueError("E_UNCHANGED")
        if (not isinstance(checked,list) or not all(map(valid,checked))
                or checked!=[at,values[at-1],new] or new==values[at-1]
                or (self._required and self._required!=(checked[1],))):
            raise ValueError("E_BINDING")
        # Same authorization, fixed IDs, position, ancestry, callers and revision checks.
        return app.accept(dict(tool="edit",target=target,at=at,old=checked[1],new=new),app.tools())

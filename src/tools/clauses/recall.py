"""Optional source view. Reattach facts from the current, verified selection.
No value inference, action choice or privilege to publish is added.
"""


class SourceEvidence:
    def accept(self,action,offered):
        response=super().accept(action,offered)
        if not isinstance(response,dict) or "program" not in response or not getattr(self,"selected",()):
            return response
        if not self.session or self.session!=self.offer_session or self.initial!=self.hashes():
            self.refs={}
            self.selected=()
            self.session=None
            self.closed=True
            return dict(error="E_SNAPSHOT",status="stale")
        facts=[]
        for target in self.selected:
            ref=self.refs[target]
            graph,node=self.bound(target)
            public=graph.public[node]
            # Never present a shared calculation as a local one.
            if len(public)!=1:
                raise ValueError("E_REFERENCE")
            key,=public
            facts.append(dict(target=target,함수=ref["alias"]+"::"+ref["function"],
                              연결된공개함수=graph.names[key],values=list(map(int,ref["values"]))))
        return dict(response,앞서확인한후보=facts,
                    확인="위 원문과 요청이 일치하면 후보 한 곳의 target, at(1부터), old, new로 edit. 불분명하면 ask.")

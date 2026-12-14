"""Open an already-selected task statement. A selection is not permission to change it.

Keep the verified panel and the focus in the editor, not in model-provided JSON.
A path alone is not identity. Retain the revision and ID from the original click.
"""
from dataclasses import dataclass
import json
from launch_edit import check,digest,parse
from launch_location import Locations,Located

@dataclass(frozen=True)
class Selection:
    revision:str
    statement:str
    path:str

@dataclass(frozen=True)
class Focus:
    panel:Locations
    selection:Selection
    card:Located
    key:str

    def preview(self):
        # The full ID and command remain visible to the independent approver.
        return {k:(self.key if k=="key" else v) for k,v in self.card.__dict__.items() if k!="index"}

    def confirm(self,*,key,path,read,issued,scope,old,new):
        check(type(key) is str and key==self.key)
        check(self==focus(self.panel,self.selection))
        return self.panel.confirm(self.card,key=self.panel.key,path=path,read=read,issued=issued,
                                  scope=scope,old=old,new=new)

def focus(panel,selection):
    check(type(panel) is Locations and type(selection) is Selection)
    check(all(type(x) is str and x for x in (selection.revision,selection.statement,selection.path)))
    view=panel.request.view
    check(view.origin.read_bytes()==view.package and parse(view.package)["revision"]==selection.revision)
    hits=[j for j,i in enumerate(panel.indices,1) if view.rows[i].statement==selection.statement]
    check(len(hits)==1)
    card=panel.propose(key=panel.key,index=hits[0])
    check(card.path==selection.path and view.paths.count(card.path)==1)
    # Bind to this selection, not just to the shared panel. A receipt for an
    # indistinguishable sibling must fail even when all counts coincide.
    payload=["omnis-focus/1",panel.key,selection.revision,selection.statement,selection.path,card.command]
    key=digest(json.dumps(payload,separators=(",",":")).encode())
    return Focus(panel,selection,card,key)

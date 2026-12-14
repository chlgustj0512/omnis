"""Only the local client can supply the retained menu key. No approval channel here."""
from launch_edit import check,parse
from launch_location import Locations

def suggestion(panel, *, key, reply):
    check(type(panel) is Locations and type(key) is str and key==panel.key)
    check(type(reply) is str)
    data=parse(reply)
    check(type(data) is dict and set(data)=={"pick"} and type(data["pick"]) is int)
    return panel.propose(key=key,index=data["pick"]) if data["pick"]!=0 else None

def named_rows(panel):
    """Lossless projection of the compact columns; no reconstruction by the model."""
    check(type(panel) is Locations)
    return named_display(panel.display(compact=True))

def named_display(display):
    if "hold" in display:return dict(display)
    fields=display["fields"]
    check(len(fields)==len(set(fields)))
    result={k:v for k,v in display.items() if k!="fields"}
    result["rows"]=[dict(zip(fields,row,strict=True)) for row in display["rows"]]
    return result

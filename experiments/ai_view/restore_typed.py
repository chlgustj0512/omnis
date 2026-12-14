"""Projection for a single pinned menu. Keep all field names and the whole key.
Elide repeated type tags only for exactly reconstructible argument literals.
"""
from restore_selection import check, parse
from restore_query import encode

def _transform(panel,pack):
    for row in panel["rows"]:
        kind=row["종류"]
        check(kind in ("integer","boolean","text"))
        for field in ("현재","복구"):
            value=row[field]
            if pack:
                check(type(value) is list and len(value)==2 and value[0]==kind)
                value=value[1]
            if kind=="integer":
                # Canonical exact decimals stay strings, even outside the hardware range.
                check(type(value)is str and 1<=len(value)<=4096 and value.isascii())
                digits=value.removeprefix("-")
                check(digits.isdigit() and (not digits.startswith("0") or value=="0"))
            else:
                check(type(value)is (bool if kind=="boolean"else str))
            row[field]=value if pack else [kind,value]
    return panel

def decode(view,live_key,text):
    check(type(text)is str and len(text.encode())<=2*1024*1024)
    panel=parse(text)
    check(type(panel)is dict and encode(panel)==text)
    check(type(live_key)is str and live_key==view.key and panel.get("key")==live_key)
    try:
        full=_transform(panel,False)
        check(encode(full)==encode(view.panel()))
        return full
    except (TypeError,AttributeError,KeyError,ValueError)as exc:
        raise ValueError("E_RESTORE_TYPED") from exc

def compact(view):
    result=_transform(view.panel(),True)
    decode(view,view.key,encode(result))
    return result

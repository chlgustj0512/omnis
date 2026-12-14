"""Prospective wire contract. Strict reads and edits are disjoint, never coerced."""
from copy import deepcopy
import json


def schema(base):
    fields=base["properties"]
    names=fields["tool"]["enum"]
    if set(fields)!={"tool","target","old","new","at"} or not set(names)<={"list","source","ask","edit"}:
        raise ValueError("E_GUIDE_SCHEMA")
    read=["list","source","ask"]
    options=[]
    if any(k in names for k in read):
        props={"tool":{"type":"string","enum":[k for k in names if k in read]}}
        options.append(dict(type="object",properties=props,required=["tool"],additionalProperties=False))
    if "edit" in names:
        props=deepcopy(fields)
        props["tool"]["enum"]=["edit"]
        options.append(dict(type="object",properties=props,required=list(props),additionalProperties=False))
    if not options:
        raise ValueError("E_CLOSED")
    return {"oneOf":options} if len(options)>1 else options[0]


def validate(raw,base,parser):
    """parser supplies the original integer limits, UTF-8 and duplicate-key checks."""
    cmd=parser(raw)
    if not cmd or cmd["tool"] not in base["properties"]["tool"]["enum"]:
        return None
    if set(cmd)!=set(json.loads(raw)):
        return None
    return cmd

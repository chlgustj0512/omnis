"""Expose edit only after an actual nonempty list reply in the current conversation.
A schema narrows choices. The native revision and typed-site checks remain mandatory.
"""
from copy import deepcopy
import json
import omnis_values as values

def listed(messages):
    # Only the host inserts tool replies. Never parse the user request, tool
    # name alone, or untrusted assistant text as a successful lookup.
    if len(messages)<4 or len(messages)%2:return False
    for i in range(2,len(messages),2):
        sender,reply=messages[i:i+2]
        if sender.get("role")!="assistant" or reply.get("role")!="user":return False
        try:
            action=json.loads(sender["content"])
            response=json.loads(reply["content"])
        except (KeyError,TypeError,ValueError):return False
        if action not in ({"tool":"list"},{"tool":"uses"}):continue
        if not isinstance(response,dict) or "error" in response:return False
        rows=response.get("값목록")
        if not isinstance(rows,list) or not rows:return False
        if not all(type(row) is dict and type(row.get("site")) is int and row["site"]==j
                   for j,row in enumerate(rows,1)):return False
        return True
    return False

def schema(messages,*,after_lookup=True):
    result=deepcopy(values.SCHEMA)
    if after_lookup and not listed(messages):
        result["oneOf"]=[entry for entry in result["oneOf"] if "edit" not in entry["properties"]["tool"]["enum"]]
    return result

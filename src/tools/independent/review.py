"""A stateless review keeps the query and the actual result, with no first decision."""
ROLES = ("system", "user", "assistant", "user", "assistant", "user")


def without_decision(messages):
    """Fail closed if the lookup protocol changes. Only plain text is forwarded."""
    if not isinstance(messages,(tuple,list)) or len(messages)!=len(ROLES):
        raise ValueError("E_REVIEW_DIALOG")
    for message,role in zip(messages,ROLES,strict=True):
        if (type(message)!=dict or set(message)!={"role","content"} or message["role"]!=role
                or type(message["content"])!=str or not message["content"]):
            raise ValueError("E_REVIEW_DIALOG")
    return [dict(messages[i]) for i in (0,1,2,3,5)]

"""Check archived host inputs without loading the historical benchmark suites."""

LINK_IMAGES = {
    "view.obc": "26fbb5cc7c7dd72841e4fa9357a1c8db1f2964f407ca8d9f6d394e7a7f09e4e7",
    "stateview.obc": "5845b793ff863228d1f8a53fca22592239a1799915a2528c4d92588186fe4538",
    "romview.obc": "3b2a2e73f7e71ded5c3094de9ae5a6407a15989bb26f11ce11e3dfc90b97d82a",
    "denseview.obc": "c432fef9061ad20df3ffeac40da5100a2ebc49e24bb0ce68b82101c9c48a8444",
    "pageview.obc": "24fe319bffdc622171cad8b5138a0884664be46927f1d9dad5eecb6f94ebeefc",
}


def matches_generation(doc, images, stage):
    files = doc["verified"]
    present = [files[k] == value for k, value in images.items() if k in files]
    assert not any(present) or all(present), f"mixed {stage} assembly generations"
    return any(present)


def direct_links(doc):
    return matches_generation(doc, LINK_IMAGES, "link")


def host_view_count(doc):
    return 8 if direct_links(doc) else 10


def host_outputs(doc):
    paths = {
        "gates_front.inc", "gates_net.inc", "stage/bootstrap/lower/standalone.inc", "stage/seed/main.c",
        "stage/bootstrap/portable/board.inc", "stage/bootstrap/lower/expr_link.c",
        "stage/bootstrap/portable/board.c", "compiler.c",
    }
    if not direct_links(doc):
        paths.update({"readback_words.inc", "readback_imports.inc"})
    assert len(paths) == host_view_count(doc)
    return paths | {"doctor.obc", "view.obc", "doctor.json", "views.json", "component_ids.h"}

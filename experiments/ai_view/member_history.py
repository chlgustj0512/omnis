"""Resolve exact slots of immutable Omnis collection values in a v2 capture."""
from dataclasses import dataclass, replace
from unicodedata import normalize


OPERATIONS = {"build", "copy", "put", "append", "at", "field", "element", "replace", "replacement-value"}
OPERATIONS.update({"array-get", "array-at", "array-length", "from-list", "to-list"})
FORWARD = {"read","write","argument","return","wrap","unpack","wait","send","receive","iterator"}


@dataclass(frozen=True, slots=True)
class Shape:
    layout: int
    size: int
    tree: dict
    shift: int
    fallback: int
    constructed: bool

    def item(self, slot):
        tree = self.tree
        for shift in range(self.shift, 0, -4):
            tree = tree.get(slot >> shift & 15)
            if tree is None: return None
        return tree.get(slot & 15)

    def updated(self, size, changes):
        # A radix tree gives old aliases their original slots. A write copies
        # at most one small dictionary per four index bits, including on forks.
        shift, tree = self.shift, self.tree
        while size > 1 << (shift+4):
            tree, shift = {0:tree}, shift+4
        def put(branch, level, key, value):
            group = key >> level & 15
            fresh = branch.copy()
            fresh[group] = put(branch.get(group, {}),level-4,key,value) if level else value
            return fresh
        for key,value in changes:
            tree = put(tree,shift,key,value)
        return Shape(self.layout,size,tree,shift,self.fallback,self.constructed)


class Members:
    def __init__(self):
        self.layouts = {}
        self.shapes = {}
        self.accesses = {}
        self.envelopes = {}

    def layout(self, row):
        t, fields = row.get("type"), row.get("fields")
        if type(t) is not int or t<=0 or t in self.layouts or not isinstance(fields,list):
            raise ValueError("invalid record layout")
        names, ordered = set(), {}
        for f in fields:
            if (not isinstance(f,list) or len(f)!=3 or type(f[0]) is not int or not 0<=f[0]<len(fields)
                    or f[0] in ordered or not isinstance(f[1],str) or not f[1] or f[1] in names
                    or type(f[2]) is not int or f[2] not in (0,1)):
                raise ValueError("invalid record field")
            ordered[f[0]]=f[1],bool(f[2])
            names.add(f[1])
        self.layouts[t]=ordered

    def forward(self, seq, kind, parents, detail):
        if kind in FORWARD and parents and parents[0] in self.shapes:
            self.shapes[seq]=self.shapes[parents[0]]
            tags=self.envelopes.get(parents[0],())
            if kind=="wrap":
                if detail not in ("some","ok","err","confirmed","unknown_value","execution_failed","stopped"):
                    raise ValueError("unknown collection envelope")
                tags=(detail,*tags)
            elif kind=="unpack":
                if not tags: raise ValueError("missing collection envelope")
                tags=tags[1:]
            elif kind=="receive": tags=("ok",*tags)
            elif kind=="wait" and detail=="failed":
                if tags[:1]!=("err",): raise ValueError("missing failed body")
                tags=("err","execution_failed",*tags[1:])
            if tags: self.envelopes[seq]=tags

    def shape(self, seq, layout, size):
        shape=self.shapes.get(seq)
        if shape is None:
            # For example task.issues produces a list outside user constructors.
            return Shape(layout,size,{},0,seq,False)
        if self.envelopes.get(seq) or (shape.layout,shape.size)!=(layout,size):
            raise ValueError("collection layout or length changed")
        return shape

    def read(self, shape, slot):
        value=shape.item(slot)
        if value is not None: return "value",value
        if not shape.constructed: return "boundary",shape.fallback
        if shape.layout>0 and self.layouts[shape.layout][slot][1]: return "default-none",shape.fallback
        raise ValueError("read of an uninitialized collection slot")

    def step(self, seq, kind, parents, meta):
        if not isinstance(meta,list) or len(meta)<3 or any(type(k) is not int for k in meta):
            raise ValueError("invalid collection metadata")
        layout,size,slot,*slots=meta
        if (not 0<=size<2**31 or layout< -1 or layout>0 and (layout not in self.layouts or len(self.layouts[layout])!=size)
                or any(not 0<=s<size for s in slots) or len(set(slots))!=len(slots)):
            raise ValueError("invalid collection shape")
        if kind in ("build","copy"):
            copy=kind=="copy"
            if layout>0: valid_count=len(parents)==len(slots)+int(copy)
            elif layout==-1: valid_count=not slots and len(parents)==size
            else: valid_count=not slots and len(parents) in (0,size)
            if slot!=-1 or copy and (layout<=0 or not parents) or not valid_count:
                raise ValueError("invalid constructor inputs")
            shape=self.shape(parents[0],layout,size) if copy else Shape(layout,size,{},0,seq,True)
            indices=slots if layout>0 else range(len(parents))
            self.shapes[seq]=shape.updated(size,zip(indices,parents[int(copy):],strict=True))
            return kind,parents
        if slots:
            raise ValueError("unexpected constructor fields")
        if kind in ("array-length","to-list","from-list"):
            convert=kind=="from-list"
            if (len(parents)!=1 or layout!=(0 if convert else -1)
                    or (not 0<=slot<=1048576 if convert else slot!=-1)):
                raise ValueError("invalid array conversion or length")
            container=parents[0]
            shape=self.shape(container,layout,size)
            access={"containerEvent":container,"size":size}
            self.accesses[seq]=access
            if convert:
                access["expectedSize"]=slot
                if size!=slot:
                    access["state"]="length-mismatch"
                    return "from-list-none",parents
                self.envelopes[seq]=("some",)
            if kind!="array-length":
                self.shapes[seq]=replace(shape,layout=-1 if convert else 0)
            return kind,parents
        if kind=="replacement-value":
            if layout or not 0<=slot<size or len(parents)!=2:
                raise ValueError("invalid replacement value")
            index, item=parents
            self.forward(seq,"read",[item],None)
            self.accesses[seq]={"size":size,"member":slot+1,"indexEvent":index,"originEvent":item}
            return kind,parents
        if kind=="replace":
            if layout or not -1<=slot<size or len(parents)!=3:
                raise ValueError("invalid list replacement")
            container,index,item=parents
            shape=self.shape(container,0,size)
            access={"containerEvent":container,"indexEvent":index,"size":size}
            self.accesses[seq]=access
            if slot<0:
                access["state"]="out-of-range"
                return "replace-none",[index]
            source=self.accesses.get(item,{})
            if (item!=seq-1 or source.get("member")!=slot+1 or source.get("indexEvent")!=index
                    or source.get("size")!=size or "containerEvent" in source):
                raise ValueError("missing matching replacement value")
            self.shapes[seq]=shape.updated(size,[(slot,item)])
            self.envelopes[seq]=("some",)
            access.update(member=slot+1,state="value",originEvent=item)
            return kind,parents
        if kind in ("put","append"):
            append=kind=="append"
            if len(parents)!=2 or not 0<=slot<size or layout<0 or append and (layout or slot!=size-1):
                raise ValueError("invalid collection update")
            shape=self.shape(parents[0],layout,size-int(append))
            self.shapes[seq]=shape.updated(size,[(slot,parents[1])])
            return kind,parents
        indexed=kind in ("at","array-at")
        if (len(parents)!=(2 if indexed else 1) or (layout>0)!=(kind=="field")
                or (kind=="at" and layout!=0) or (kind in ("array-at","array-get") and layout!=-1)
                or not (0<=slot<size or indexed and slot==-1)):
            raise ValueError("invalid collection selection")
        container=parents[0]
        shape=self.shape(container,layout,size)
        access={"containerEvent":container,"size":size}
        self.accesses[seq]=access
        if indexed:
            access["indexEvent"]=parents[1]
        if slot<0:
            access["state"]="out-of-range"
            # The read inspected the index and observed the length. No
            # element was loaded. The container event remains navigable.
            return "index-none",[parents[1]]
        key=self.layouts[layout][slot][0] if layout>0 else slot+int(layout==0)
        state,origin=self.read(shape,slot)
        access.update(member=key,state=state,originEvent=origin)
        if state=="default-none": return "field-default",[]
        if state=="boundary": return "member-boundary",[origin,*parents[1:]]
        if origin in self.shapes:
            self.shapes[seq]=self.shapes[origin]
            tags=self.envelopes.get(origin,())
            if indexed: tags=("some",*tags)
            if tags: self.envelopes[seq]=tags
        return kind,[origin,*parents[1:]]

    def select(self, root, path):
        trail=[]
        for key in path:
            shape=self.shapes.get(root)
            if shape is None: raise ValueError("선택한 값에는 확인할 수 있는 하위 칸이 없습니다.")
            if shape.layout>0:
                fields=self.layouts[shape.layout]
                name=normalize("NFC",key)
                slot=next((s for s,(field,_) in fields.items() if field==name),None)
            else:
                slot=int(key)-int(shape.layout==0) if isinstance(key,str) and key.isascii() and key.isdecimal() else None
            if slot is None or not 0<=slot<shape.size:
                raise ValueError(f"해당 모음에서 칸을 찾을 수 없습니다 ({key}).")
            state,origin=self.read(shape,slot)
            trail.append({"containerEvent":root,"member":key,"state":state,"originEvent":origin})
            if root in self.envelopes: trail[-1]["through"]=list(self.envelopes[root])
            root=origin
            if state!="value" and len(trail)<len(path):
                raise ValueError("출처 경계 또는 없음 안의 칸은 펼칠 수 없습니다.")
        return root,trail

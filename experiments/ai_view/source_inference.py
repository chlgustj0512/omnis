"""Lower unresolved receivers and their producers to an Omnis type query in the same snapshot."""
from pathlib import Path
import json
import re
import tempfile

from source_bindings import EMPTY, ROOT, Use, literal, native
from source_expression import inspect, parser_source


ENGINE = ROOT / "src/bootstrap/bind/형식추론.omni"
FAMILIES = {"목록":"list", "배열":"array", "선택":"option", "묶음":"record", "결과":"result", "관측":"observation"}
VARIANT_SIDE = {"some":0, "none":-1, "ok":0, "err":1, "confirmed":0, "unknown_value":1}
FIXED_BINARY = {"wrap_add","wrap_sub","wrap_mul","saturate_add","saturate_sub","saturate_mul"}
FIXED_TYPE = re.compile(r"(signed|unsigned)<([0-9]+)>")
BITS_TYPE = re.compile(r"bits<([0-9]+)>")
BIT_OPERATIONS = {"bit_and","bit_or","bit_xor","bit_not","shift_left","shift_right","slice","concat","reinterpret"}


def integer_literal(tree, index):
    """Return syntactic presence and signed value, bounded beyond every supported width."""
    def ungroup(i):
        node = tree["nodes"][i-1]
        while node["kind"]=="group":
            node = tree["nodes"][node["children"][0]-1]
        return node
    node = ungroup(index)
    negative = False
    if node["kind"]=="unary" and node["op"] in ("+","-"):
        negative = node["op"]=="-"
        node = ungroup(node["children"][0])
    if node["kind"]!="number":
        return (0,0)
    digits = tree["tokens"][node["first"]-1]["value"]
    if not digits.isascii() or not digits.isdecimal():
        return (0,0)
    digits = digits.lstrip("0")
    magnitude = (1<<64) if len(digits)>20 else int(digits or "0")
    return (1,-magnitude if negative else magnitude)


class TypeQuery:
    def __init__(self,index,resolved,exe,binder,work):
        if not index.layouts:
            raise ValueError("자료형 정보를 제공하는 원문 분석기가 필요합니다. 프로젝트에서 .\\build.ps1 -SourceSyntax 를 실행하세요.")
        self.index, self.resolved = index, dict(resolved)
        self.types = dict(index.types)
        self.exe, self.binder, self.work = exe,binder,work
        parser = work / "reader.omni"
        parser.write_bytes(parser_source())
        self.reader = work / "reader.obc"
        native([exe,"build",parser,self.reader])
        self.trees = {}
        self.steps = []
        self.step_ids = {}
        self.memo = {}
        self.active = set()
        self.by_spelling = {spelling:k for k,(spelling,_) in index.layouts.items()}
        self.uses = {(u.statement,u.role,u.begin):u for u in index.sites.values()}

    def step(self,op,args=(),value=0,fields=()):
        key = op,value,tuple(args),tuple(fields)
        if key not in self.step_ids:
            self.steps.append(key)
            self.step_ids[key] = len(self.steps)
        return self.step_ids[key]

    def known(self,key):
        return self.step("known",value=key)

    def expected_list(self,item):
        """Intern a downward list constraint even if no source declaration spells list<T>."""
        descriptor = ("list",(item,0),0)
        for key,entry in self.types.items():
            if entry==descriptor:
                return key
        key = len(self.types)+1
        self.types[key] = descriptor
        return key

    def tree(self,stmt):
        if stmt not in self.trees:
            n = self.index.nodes[stmt]
            tree,code = inspect(self.index.paths[n.file],n.path,exe=self.exe,parser=self.reader)
            if code and tree.get("code")=="E_RESOURCE":
                raise ValueError("E_RESOURCE 식 판독기의 자원 한도를 넘었습니다.")
            self.trees[stmt] = tree if not code else None
        return self.trees[stmt]

    def declaration(self,u):
        if u.key not in self.resolved:
            self.resolved.update(self.index.resolve([u.statement],self.exe,self.binder,infer=False))
        return self.resolved[u.key]

    def producer(self,decl):
        if decl.type_key:
            return self.known(decl.type_key)
        stmt = decl.parent if decl.kind=="case" else decl.number
        tree = self.tree(stmt) if decl.kind in ("const","loop","case") else None
        if tree is None:
            return self.known(-2)
        source = self.step("seal",[self.expression(stmt,tree["root"])])
        if decl.kind=="loop":
            return self.step("element",[source])
        if decl.kind=="case":
            pattern = self.index.patterns.get(decl.number)
            if not pattern:
                return self.known(-2)
            for op in pattern:
                if op not in ("some","ok","err","confirmed","unknown_value"):
                    return self.known(-2)
                source = self.step(op,[source])
        return source

    def receivers(self,stmt):
        tree = self.tree(stmt)
        found = {}
        if tree:
            nodes,tokens = tree["nodes"],tree["tokens"]
            for n in nodes:
                c = n["children"]
                if n["kind"]=="field":
                    member = nodes[c[1]-1]
                    found[tokens[member["first"]-1]["begin"]] = c[0]
                if n["kind"]=="call" and len(c)>2:
                    head = nodes[c[0]-1]
                    if head["kind"]=="builtin" and head["op"]=="copy":
                        for child in c[2:]:
                            arg = nodes[child-1]
                            if arg["kind"]=="argument":
                                found[tokens[arg["first"]-1]["begin"]] = c[1]
        return found

    def explicit_type(self,stmt,tree,i):
        n = tree["nodes"][i-1]
        tokens = tree["tokens"]
        op,children = n["op"],n["children"]
        if n["kind"]=="type-name":
            first,mark = (tokens[n[k]-1] for k in ("first","mark"))
            uid = tokens[n["idToken"]-1]["value"].lower() if n["idToken"] else None
            u = Use(stmt,0,first["begin"],mark["end"],mark["end"],"call",mark["value"],uid,
                    first["value"] if n["first"]!=n["mark"] else None,0,0)
            binding = self.index.resolve_one(u,EMPTY,0,self.exe,self.binder)
            decl = self.index.nodes.get(binding["node"])
            return decl.type_key if binding["state"]=="found" and decl.kind=="record" else 0
        if not children:
            return self.by_spelling.get(op,0)
        if op in ("signed","unsigned","bits"):
            size = tokens[tree["nodes"][children[0]-1]["mark"]-1]["value"]
            return self.by_spelling.get(f"{op}<{size.lstrip('0') or '0'}>",0)
        item = self.explicit_type(stmt,tree,children[0])
        if not item:
            return 0
        size = -1
        if op=="array":
            size = int(tokens[tree["nodes"][children[1]-1]["mark"]-1]["value"])
        other = self.explicit_type(stmt,tree,children[1]) if op in ("task","result") else 0
        for key,(family,(a,b),_) in self.index.types.items():
            if family==op and a==item and (op not in ("task","result") or b==other):
                if size<0 or self.index.layouts.get(key,("",-1))[1]==size:
                    return key
        return 0

    def expression(self,stmt,i,expected=0):
        key = stmt,i,expected
        if key in self.memo:
            return self.memo[key]
        if key in self.active:
            return self.known(-2)
        if len(self.active)>=128:
            raise ValueError("E_RESOURCE 자료형 근거를 따라가는 깊이 한도를 넘었습니다.")
        self.active.add(key)
        try:
            result = self.lower(stmt,i,expected)
        finally:
            self.active.remove(key)
        self.memo[key] = result
        return result

    def lower(self,stmt,i,expected):
        tree = self.tree(stmt)
        nodes,tokens = tree["nodes"],tree["tokens"]
        n = nodes[i-1]
        kind,c = n["kind"],n["children"]
        want,(item,other),_ = self.types.get(expected,("",(0,0),0))
        def expr(child,hint=0):
            return self.expression(stmt,child,hint)
        def literal_list(children,key=0):
            if key:
                element = self.types[key][1][0]
                return self.step("typed",(expr(ch,element) for ch in children),key)
            return self.step("literal",map(expr,children))
        def lookup(op,base,index):
            hint = self.expected_list(item) if op=="list-at" and want=="option" else 0
            value = self.step(op,[expr(base,hint),expr(index)])
            # A list lookup can take its element type from a sibling in the same initializer.
            return value if op=="list-at" else self.step("seal",[value])
        def variant(op,children):
            side = VARIANT_SIDE[op]
            family = {"some":"option","none":"option","ok":"result","err":"result"}[op]
            if want==family:
                args = [expr(children[0],(item,other)[side])] if side>=0 else []
                return self.step("typed-variant",args,expected,[side])
            operation = "partial-"+op if family=="result" else op+"-value"
            return self.step(operation,map(expr,children))
        def token(node,k="first"):
            return tokens[node[k]-1]
        def use(node,role):
            return self.uses.get((stmt,role,token(node)["begin"]))
        def scalar(name):
            return self.known(self.by_spelling.get(name,-2))
        if expected and FIXED_TYPE.fullmatch(self.index.layouts.get(expected,("",0))[0]):
            present,number = integer_literal(tree,i)
            if present:
                return self.step("fixed-literal",value=expected,fields=[number])
        if kind=="number":
            return scalar("rational" if any(x in token(n)["value"] for x in ".eE") else "integer")
        if kind in ("string","boolean","logic","bits"):
            if kind=="bits":
                return scalar(f"bits<{len(token(n)['value'][2:].replace('_',''))}>")
            return scalar("text" if kind=="string" else kind)
        if kind=="group":
            return expr(c[0],expected)
        if kind=="list":
            return literal_list(c,expected if want=="list" else 0)
        if kind=="unary" and n["op"] in ("+","-"):
            return self.step("unary-number",map(expr,c),self.by_spelling["text"],[int(n["op"]=="-")])
        if kind=="binary" and n["op"] in ("+","-","*","/","%","^"):
            op = {"/":"division","%":"remainder","^":"power"}.get(n["op"],"numeric")
            exponent = nodes[c[1]-1]
            while exponent["kind"]=="group":
                exponent = nodes[exponent["children"][0]-1]
            # The fixed-width rule can contextualize a literal on either side.
            # Preserve presence separately from zero, even when the other type is known only downstream.
            return self.step(op,map(expr,c),self.by_spelling["rational"],
                             [int(exponent["kind"]=="number"), self.by_spelling["text"],
                              *integer_literal(tree,c[0]), *integer_literal(tree,c[1])])
        if kind=="index":
            return lookup("list-at",*c)
        if kind in ("name","call"):
            head = nodes[c[0]-1] if kind=="call" else n
            if head["kind"]=="name":
                site = use(head,"call" if kind=="call" else "read")
                if site:
                    reply = self.declaration(site)
                    if reply["state"]=="found":
                        return self.producer(self.index.nodes[reply["node"]])
                    if reply["state"]=="builtin":
                        if site.name in ("none","없음") and (not c or len(c)==1):
                            return variant("none",[])
                        if site.name in ("some","있음") and len(c)==2:
                            return variant("some",c[1:])
                        if site.name in ("ok","성공","err","실패") and len(c)==2:
                            return variant("ok" if site.name in ("ok","성공") else "err",c[1:])
                        if site.name in ("propagate","전파") and len(c)==2:
                            return self.step("ok",[expr(c[1])])
            elif head["kind"]=="builtin":
                op = head["op"]
                name = token(head)["value"]
                family = FAMILIES.get(name,name)
                if op in BIT_OPERATIONS and (family in ("bits","비트열") or op=="reinterpret"):
                    target = 0
                    if head["children"]:
                        target = self.explicit_type(stmt,tree,head["children"][0])
                        if not target:
                            return self.known(-2)
                    return self.step(op,map(expr,c[1:]),target,[self.by_spelling["text"]])
                if op=="widen" and family in ("integer","정수") and len(c)==2:
                    return self.step("widen",[expr(c[1])],self.by_spelling["integer"])
                if head["children"]:
                    type_node = head["children"][0]
                    if nodes[type_node-1]["op"] in ("signed","unsigned"):
                        target = self.explicit_type(stmt,tree,type_node)
                        if not target:
                            return self.known(-2)
                        if op=="of":
                            present,number = integer_literal(tree,c[1])
                            return self.step("fixed-literal",value=target,fields=[number]) if present else self.known(-1)
                        if op in ("wrap","saturate","checked"):
                            return self.step("fixed-"+op,[expr(c[1])],target,[self.by_spelling["text"]])
                        if op in FIXED_BINARY:
                            return self.step("fixed-pair",[expr(ch,target) for ch in c[1:]],target)
                if op=="copy" and len(c)>1:
                    return expr(c[1])
                if op=="propagate" and len(c)==2:
                    return self.step("ok",[expr(c[1])])
                if op=="at" and family in ("list","array") and len(c)==3:
                    return lookup(family+"-at",*c[1:])
                if family=="list" and op in ("append","replace"):
                    hint = expected if op=="append" else item if want=="option" else 0
                    target,(element,_),_ = self.types.get(hint,("",(0,0),0))
                    hints = [hint,element] if op=="append" else [hint,0,element]
                    args = [expr(ch,h if target=="list" else 0) for ch,h in zip(c[1:],hints,strict=True)]
                    return self.step(op,args)
                if family=="array" and op=="to_list":
                    return self.step(op,map(expr,c[1:]),self.by_spelling["integer"])
                if op=="get" and family=="array" and len(c)==3:
                    position = nodes[c[2]-1]
                    while position["kind"]=="group":
                        position = nodes[position["children"][0]-1]
                    digits = token(position)["value"]
                    if position["kind"]=="number" and digits.isascii() and digits.isdigit():
                        digits = digits.lstrip("0") or "0"
                        return self.step("array-get",map(expr,c[1:]),int(digits[:8]))
                if op=="of" and family in ("list","array") and head["children"]:
                    key = self.explicit_type(stmt,tree,head["children"][0])
                    if key:
                        return literal_list(c[1:],key)
                if op=="of" and family=="list" and not head["children"]:
                    return literal_list(c[1:],expected if want=="list" else 0)
                if op in VARIANT_SIDE and head["children"] and family in ("option","result","observation"):
                    key = self.explicit_type(stmt,tree,head["children"][0])
                    if key:
                        side = VARIANT_SIDE[op]
                        args = [expr(ch,self.types[key][1][side]) for ch in c[1:]]
                        return self.step("typed-variant",args,key,[side])
                if op=="some" and family=="option" and not head["children"] and len(c)==2:
                    return variant(op,c[1:])
                if op=="none" and family=="option" and not head["children"] and len(c)==1:
                    return variant(op,[])
                if op in ("ok","err") and family=="result" and not head["children"] and len(c)==2:
                    return variant(op,c[1:])
        if kind=="field":
            site = use(nodes[c[1]-1],"field")
            if site:
                candidates = ([self.index.by_id.get(site.identity)] if site.identity else
                              self.index.name_candidates(site))
                pairs = [v for decl in candidates if decl is not None and decl.kind=="field"
                         for v in (decl.parent,decl.type_key)]
                return self.step("field",[expr(c[0])],fields=pairs)
        return self.known(-2)

    def evaluate(self):
        def record(kind,*items):
            return "형식추론::"+kind+"("+",".join(k+":"+literal(v) for k,v in items)+")"
        types = []
        for key in range(1,len(self.types)+1):
            family,(a,b),owner = self.types[key]
            spelling,extent = self.index.layouts.get(key,("",0))
            if family=="plain":
                family = spelling
                fixed = FIXED_TYPE.fullmatch(spelling)
                if fixed:
                    family,extent = fixed[1],int(fixed[2])
                elif bits := BITS_TYPE.fullmatch(spelling):
                    family,extent = "bits",int(bits[1])
            types.append(record("형식",("family",family),
                                ("first",a),("second",b),("owner",owner),("extent",extent)))
        steps = [record("단계",("op",op),("value",v),("args",args),("fields",fields))
                 for op,v,args,fields in self.steps]
        # A private temporary source transports data without the Windows argv size limit.
        query = self.work / "query.omni"
        runner = ("\n900 함수 형식질의\n900-1 출력 목록<정수>\n900-2 반환 형식추론::수신종류("
                  +"types:["+ ",".join(types)+"],steps:["+ ",".join(steps)+"])\n")
        query.write_bytes(ENGINE.read_bytes()+runner.encode())
        return json.loads(native([self.exe,"run",query,"형식질의"]))


def recover_fields(index,missing,resolved,exe,binder):
    with tempfile.TemporaryDirectory() as temp:
        q = TypeQuery(index,resolved,exe,binder,Path(temp))
        targets = []
        by_statement = {}
        for u in missing:
            if u.statement not in by_statement:
                by_statement[u.statement] = q.receivers(u.statement)
            receiver = by_statement[u.statement].get(u.begin)
            if receiver:
                targets.append((u,q.expression(u.statement,receiver)))
        if targets:
            answers = q.evaluate()
            for u,step in targets:
                owner = answers[step-1]
                if owner:
                    resolved[u.key] = index.resolve_one(u,EMPTY,owner,exe,binder)

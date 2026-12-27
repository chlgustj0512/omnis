"""Independent decoder for the pinned OBC1 corpus, including calls and source origins.
Deliberately uses only the Python standard library, never the compiler's recipe."""
from hashlib import sha256
from io import BytesIO
from collections import Counter

OPS="""step constant load store drop unary binary short call return jump branch tag.branch
propagate field.get iter.init iter.next end make.list make.record make.copy make.variant
task.start task.wait task.cancel task.cancelled task.scope task.issues task.reason task.issue_id
task.child_failed task.cleanup task.is_cleanup file.open_read file.byte_at file.error_code
file.os_code file.receive_here file.move_read channel file.read_chunk file.chunk_length
file.chunk_at list.replace array""".split()
# Keep OPS fixed for archived coverage reports about the 45-command corpus.
CURRENT_OPS=OPS+['file.read_chunk_max','text.replace','text.take_until']
NO_ARGS={0,4,9,13,17,37,43,46,47}
ONE={2,3,10,15,18,21,23,24,25,27,28,29,30,32,33,34,35,36,40,41,42}
TWO={5,7,12,14,38,39}
THREE={6,11,16}
CALLS={8,22,26,31}
SYMBOLS="""+ - * / % ^ = != < > <= >= and or not length at append structural_equal of checked wrap saturate widen wrap_add wrap_sub wrap_mul saturate_add saturate_sub saturate_mul bit_and bit_or bit_xor bit_not shift_left shift_right concat slice reinterpret byte_length byte_at join from_utf8""".split()
CURRENT_SYMBOLS=SYMBOLS+["from_number","exact_decimal","find_any"]

def decode(data,operands=None,*,body_trace=None,table_trace=None,function_trace=None):
    body=data[:-64]
    assert sha256(body).hexdigest().encode()==data[-64:]
    stream=BytesIO(body)
    def take(n):
        s=stream.read(n)
        assert len(s)==n
        return s
    def u():
        out=0
        for shift in range(0,35,7):
            byte=take(1)[0];out|=(byte&127)<<shift
            if byte<128:
                assert out<=2147483647 and (shift==0 or byte!=0)
                return out
        raise AssertionError("bad varint")
    def strings():return take(u()).decode()
    assert take(8)==b"OBC1\r\n\x1a\n"
    v=u()
    for prefix in (19,18,17,16):
        if v==prefix:v=u()
    assert 1<=v<=15
    if v>=7:v=u();u()
    elif v>=4:v-=3
    assert 1<=v<=3
    header=stream.tell()
    u()
    if v==3:strings()
    source=strings();sites=[]
    for _ in range(u()):
        path=strings();key=strings();line=u();unit=u()if v==3 else 0
        row=dict(unit=unit,path=path,line=line)
        if key:row["id"]=key
        sites.append(row)
    if body_trace is not None:body_trace.update(types=[],commands=[])
    widths={};bits={}
    # Positions are measured from the actual stream, independently of
    # either native reader. Skip names only after strict UTF-8 decoding.
    start=stream.tell();positions=[];entries=[]
    def number():
        positions.append(stream.tell()-start)
        return u()
    def name():return take(number()).decode()
    families=("machine option observation result list record task task_reason task.start_error task.stop_reason "
        "task.issue file.source file.reader file.error file.receiver channel.receive_end channel.send_end "
        "channel.error file.chunk array").split()
    for t in range(6,number()):
        off=stream.tell()-start
        kind=number();code=item=None
        row=dict(type=t,offset=off,family=families[kind])
        if kind==5:
            row["name"]=name()
            if v==3:row["origin"]=number()
            if v>=2:
                exposure=number()
                if exposure:row.update(scope=exposure,module=name())
            row["fields"]=[[name(),number()]for _ in range(number())]
        elif kind==0:
            code=number()
            if code>=128:
                widths[t]=(code-127+7)//8;bits[t]=code-127
                row["width"]=code-127
            else:row.update(signed=bool(code%2),width=code//2+1)
        else:
            item=number();other=number()
            if item:row["first"]=item
            if kind==19:row["length"]=other
            elif other:row["second"]=other
        row["bytes"]=stream.tell()-start-off
        entries.append(row)
        if body_trace is not None:body_trace['types'].append((t,kind,code,item))
    if table_trace is not None:
        chunks=0;boundary=0
        for position in positions:
            if position>=boundary:chunks+=1;boundary=position+128
        table_trace.update(reader="omnis",offset=start,bytes=stream.tell()-start,words=len(positions),
            chunks=chunks,builtins=["integer","rational","boolean","text","logic"],rows=entries)
    functions=[];entries=[];start=stream.tell();positions=[]
    for j in range(number()):
        at=stream.tell()-start
        label=name();loc=number()
        scope=number() if v>=2 else 0
        mod=name() if scope else None
        result=number();params=number()
        slots=[number() for _ in range(number())]
        it=number();size=number()
        functions.append(dict(name=label,module=mod,source=sites[loc],count=size))
        item=dict(slot=j+1,offset=at,bytes=stream.tell()-start-at,name=label,origin=loc,
                  **sites[loc],result=result,inputs=slots[:params],locals=slots[params:],
                  iterators=it,instructions=size)
        if mod:item.update(scope=scope,module=mod)
        entries.append(item)
    if function_trace is not None:
        chunks=0;boundary=0
        for position in positions:
            if position>=boundary:chunks+=1;boundary=position+128
        function_trace.update(reader="omnis",offset=start,bytes=stream.tell()-start,
                              words=len(positions),chunks=chunks,rows=entries)
    offset=stream.tell()
    counts=Counter();links=[];same_count=0
    for slot,f in enumerate(functions,1):
        for pc in range(1,f["count"]+1):
            tag=u();assert tag<128
            op=tag&31
            if op==31:op+=u()
            assert op<len(CURRENT_OPS),op
            counts[CURRENT_OPS[op]]+=1
            if tag&32:
                assert pc>1
                same_count+=1
            else:origin=sites[u()];line=u()
            t=0 if tag&64 else u()
            symbol=None
            if op in NO_ARGS:pass
            elif op in ONE or op==45:u()
            elif op in (5,6):
                symbol=CURRENT_SYMBOLS[u()]
                inputs=[u()for _ in range(op-4)]
                if operands is not None:
                    operands.append(dict(slot=slot,pc=pc,origin=origin,line=line,type=t,data=symbol,inputs=inputs))
            elif op in TWO:u();u()
            elif op in THREE:u();u();u()
            elif op==1:
                if t in widths:
                    number=int.from_bytes(take(widths[t]),"little")
                    assert number<2**bits[t]
                    literal="0b"+format(number,"0"+str(bits[t])+"b")
                elif t in (1,2,4):literal=strings()
                else:
                    assert t in (3,5)
                    b=u();assert b<=(2 if t==5 else 1)
                    literal=["false","true","unknown"][b]
                if operands is not None:
                    operands.append(dict(slot=slot,pc=pc,origin=origin,line=line,type=t,data=literal,inputs=[]))
            elif op in CALLS or op in (19,20):
                if op in CALLS:
                    target=u()+1
                    assert 1<=target<=len(functions)
                    links.append(dict(slot=slot,target=target,site=dict(instruction=pc,operation=CURRENT_OPS[op],
                                                                        **origin,instructionLine=line)))
                for _ in range(u()):u()
                if op in (22,26,31):assert u()in (0,1)
            elif op==44:
                u()
                if u()==0:u()
            else:raise AssertionError(op)
            if body_trace is not None:
                body_trace['commands'].append((slot,pc,CURRENT_OPS[op],symbol,line,origin))
        assert op==17
    assert stream.tell()==len(body)
    return dict(headerBytes=header,source=source,declarationBytes=offset-header,instructionBytes=len(body)-offset,
                counts=dict(sorted(counts.items())),same=same_count,links=links,functions=functions)

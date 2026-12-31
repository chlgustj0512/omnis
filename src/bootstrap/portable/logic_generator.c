/* The compiler has consumed every expression plan before hardware emission.
   Switch its private generator VM once, without disturbing the live source
   graph in the compiler or sharing runtime objects across allocators. */
#include "generator.c"
#include "logic_api.h"

static int logic_fn=-1;
static Type logic_rows,logic_pins;

void om_logic_start(void) {
    require_generator(logic_fn<0 && !task_run->temps);
    reset_document();
    active_lock=NULL;
    obc_proof_work=0;
    begin_execution_budget(0);
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    size_t size;
    const char *code=om_logic_code(&size);
    tool_document_location("<omnis>/logic.obc");
    load_obc(code,size);
    logic_fn=find_callable("회로출력::쓰기");
    Function *fn=&functions[logic_fn];
    Type texts=compound_type(F_LIST,TY_TEXT,0);
    require_generator(fn->params==1 && fn->result==compound_type(F_RESULT,texts,TY_TEXT));
    logic_pins=compound_type(F_LIST,TY_INTEGER,0);
    logic_rows=fn->inputs[0]->declared;
    require_generator(types[logic_rows].family==F_LIST);
    record_layout(types[logic_rows].first,6,(const char*[]){"form","idx","x","y","sel","pins"},
        (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,logic_pins});
    fold_require_pure(&logic_fn,1);
    gc_begin();
}
static Value logic_index(int n) {
    require_generator(n>=0);
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=n!=0,.n=(unsigned)n,.d=1}};
}
void om_logic_lines(const LogicCell *cells,int count,LogicSink sink,void *context) {
    require_generator(logic_fn>=0 && count>0 && count<=LOGIC_BATCH);
    Value arg={.type=logic_rows,.storage=list_storage(count,count)};
    GcRoot keep;
    gc_push(&keep,&arg,1);
    for(int j=0;j<count;++j) {
        const LogicCell *c=cells+j;
        Value row={.type=types[logic_rows].first,.length=6,.storage=list_storage(6,6)};
        Value *v=row.storage->items;
        v[0]=(Value){.type=TY_TEXT,.text=c->form};
        v[1]=logic_index(c->idx);
        v[2]=logic_index(c->x);
        v[3]=logic_index(c->y);
        v[4]=logic_index(c->sel);
        v[5]=(Value){.type=logic_pins};
        if(c->pins) {
            require_generator(count==1 && c->x>=1 && c->x<=64);
            v[5].storage=list_storage(c->x,c->x);
            for(int bit=0;bit<c->x;++bit) v[5].storage->items[bit]=logic_index(c->pins[bit]);
            v[5].length=v[5].storage->used=(unsigned)c->x;
        }
        row.storage->used=6;
        arg.storage->items[j]=row;
        arg.storage->used=++arg.length;
    }
    begin_execution_budget(0);
    Value reply=run_core_args(logic_fn,&arg,(const int[]){0});
    Value lines=unwrap(reply);
    if(reply.tag==V_ERR) om_fail("E_HDL_WRITER","회로 출력기가 연결을 거절했습니다. %s",lines.text);
    require_generator(reply.tag==V_OK && lines.length==(unsigned)count);
    for(int j=0;j<count;++j) {
        const char *s=lines.storage->items[j].text;
        require_generator(s && *s && strlen(s)<=1024);
        for(const char *p=s;*p;++p) require_generator(*p>=32 && *p<=126);
        sink(context,j,s);
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}

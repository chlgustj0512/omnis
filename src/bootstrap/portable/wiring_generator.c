/* The compiler has consumed every expression plan before hardware emission.
   Switch its private generator VM once, without disturbing the live source
   graph in the compiler or sharing runtime objects across allocators. */
#include "generator.c"
#include "wiring_api.h"

static int logic_fn=-1;
static Type logic_rows,logic_pins;

static int route_fn,table_fn,table_limit;
static Value number_table;

void om_wiring_open(int highest) {
    table_limit=highest<64?64:highest;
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
    route_fn=find_callable("회로출력::연결검사");
    table_fn=find_callable("회로출력::번호표");
    for(int j=0;j<function_count;j++) {
        Node *node=functions[j].node;
        if(node->module && equal(node->module,"회로출력") && equal(node->name,"표로쓰기"))
            logic_fn=j;
    }
    require_generator(logic_fn>=0);
    Type texts=compound_type(F_LIST,TY_TEXT,0);
    Type rendered=compound_type(F_RESULT,texts,TY_TEXT);
    Function *fn=&functions[logic_fn],*route=&functions[route_fn],*table=&functions[table_fn];
    require_generator(table->params==1 && table->result==rendered && table->inputs[0]->declared==TY_INTEGER);
    require_generator(fn->params==2 && fn->result==rendered && fn->inputs[1]->declared==texts);
    logic_pins=compound_type(F_LIST,TY_INTEGER,0);
    logic_rows=fn->inputs[0]->declared;
    require_generator(route->params==5 && route->result==compound_type(F_RESULT,logic_pins,TY_TEXT));
    require_generator(route->inputs[0]->declared==TY_INTEGER && route->inputs[1]->declared==logic_rows);
    for(int j=2;j<5;j++) require_generator(route->inputs[j]->declared==logic_pins);
    require_generator(types[logic_rows].family==F_LIST);
    record_layout(types[logic_rows].first,6,(const char*[]){"form","idx","x","y","sel","pins"},
        (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,logic_pins});
    fold_require_pure((int[]){logic_fn,route_fn,table_fn},3);
    gc_begin();
}
static Value logic_index(int n) {
    require_generator(n>=0);
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=n!=0,.n=(unsigned)n,.d=1}};
}

static Value wiring_indices(const int *p,int count) {
    Value list={.type=logic_pins};
    if(count>0) {
        list.storage=list_storage(count,count);
        for(int i=0;i<count;i++) list.storage->items[i]=logic_index(p[i]);
        list.length=list.storage->used=(unsigned)count;
    }
    return list;
}
static Value wiring_cells(const LogicCell *cells,int count) {
    Value arg={.type=logic_rows,.storage=list_storage(count,count)};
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
            v[5]=wiring_indices(c->pins,c->x);
        }
        row.storage->used=6;
        arg.storage->items[j]=row;
        arg.storage->used=++arg.length;
    }
    return arg;
}

int om_wiring_block(int base,const LogicCell *rows,int size,const int *roots,int count,
                    const int *inputs,int ports,const int *widths,int registers,int *selected) {
    require_generator(logic_fn>=0 && !number_table.length && size>0 && size<=ROUTE_BATCH && count<=size);
    begin_execution_budget(0);
    Value args[]={logic_index(base),wiring_cells(rows,size),wiring_indices(roots,count),
                  wiring_indices(inputs,ports),wiring_indices(widths,registers)};
    GcRoot keep;
    gc_push(&keep,args,5);
    Value reply=run_core_args(route_fn,args,(const int[]){0,1,2,3,4});
    Value result=unwrap(reply);
    if(reply.tag==V_ERR) om_fail("E_NET_ROUTE","회로 연결 검사에서 거절했습니다. %s",result.text);
    require_generator(reply.tag==V_OK && result.length<=(unsigned)size*4);
    int used=(int)result.length;
    for(int j=0;j<used;j++) selected[j]=generator_index(list_item(result,j),(unsigned)(base+size-1));
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return used;
}

/* Keep the table across writer batches only. Simulation never needs it. */
void om_logic_start(void) {
    require_generator(logic_fn>=0 && !number_table.length);
    begin_execution_budget(0);
    Value arg=logic_index(table_limit);
    Value reply=run_core_args(table_fn,&arg,(const int[]){0});
    number_table=unwrap(reply);
    require_generator(reply.tag==V_OK && number_table.length==(unsigned)table_limit+1);
    gc_begin();
}

void om_logic_lines(const LogicCell *cells,int count,LogicSink sink,void *context) {
    require_generator(number_table.length && count>0 && count<=LOGIC_BATCH);
    begin_execution_budget(0);
    Value args[]={wiring_cells(cells,count),number_table};
    GcRoot keep;
    gc_push(&keep,args,2);
    Value reply=run_core_args(logic_fn,args,(const int[]){0,1});
    Value lines=unwrap(reply);
    if(reply.tag==V_ERR) om_fail("E_HDL_WRITER","회로 출력기가 연결을 거절했습니다. %s",lines.text);
    require_generator(reply.tag==V_OK && lines.length==(unsigned)count);
    for(int j=0;j<count;++j) {
        const char *s=generator_object(lines,j).text;
        require_generator(s && *s && strlen(s)<=1024);
        for(const char *p=s;*p;++p) require_generator(*p>=32 && *p<=126);
        sink(context,j,s);
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}

/* A separate instance of the verified runtime for the prepared Omnis generator.
   It has no access to the source program's type handles or heap. */
#define OMNIS_GENERATOR_EXPORT
#include "generator_vm.h"
#ifdef OMNIS_PORTABLE
#include "../bind/local_vm.h"
#define OM_PROFILE_CLIENT 1
static int builtin_rows,profile_input;
static unsigned direct_rows;
unsigned om_direct_rows(void) { return direct_rows; }
#endif
#define wmain generator_image_driver
#if defined(OMNIS_SOURCE_COMPILER)
#include "gates_front.inc"
#elif defined(OMNIS_ARCHIVED_HOST) && (defined(OMNIS_DENSE_HOST) || defined(OMNIS_PAGES_HOST))
#include "dense_main.c"
#else
#include "../../seed/main.c"
#endif
#undef wmain

static int start_fn,update_fn,plan_fn,finish_fn,chunk_type;
static int fields_fn=-1,annotations_fn=-1,tree_fn=-1;
static Type word_type,word_list,point_list;
int om_run_image(int argc,wchar_t **argv) {
#ifdef OMNIS_PORTABLE
    profile_input=1;
#endif
#ifdef OMNIS_SOURCE_COMPILER
    if(om_memory.enabled) om_policy=&om_memory;
#endif
    return generator_image_driver(argc,argv);
}
static void require_generator(int valid) {
    if(!valid) om_fail("E_GENERATOR_PROFILE","문장 계획 생성기의 규격이나 응답을 확인하세요.");
}
static void record_layout(Type t,int count,const char *const *names,const Type *fields) {
    require_generator(types[t].family==F_RECORD && core_records[t].count==count);
    Node *field=record_decls[t]->child;
    for(int i=0;i<count;++i,field=field->next)
        require_generator(field && field->slot==i && equal(field->name,names[i]) &&
                          (!fields || fields[i]==field->declared));
}
static void check_reader(Type state,Type error);
void om_generator_open(const char *path) {
    size_t bytes;
    const char *image;
#ifdef OMNIS_PORTABLE
    if(!path) {
        builtin_rows=1;
        tool_document_location("<omnis>/generator.obc");
        image=om_builtin_generator(&bytes);
    } else
#endif
    {
        tool_document_location(path);
        image=read_file_bytes(path,ONS_LIMIT,&bytes);
    }
    load_obc(image,bytes);
    start_fn=find_entry("글자분석::시작");
    update_fn=find_callable("글자분석::읽기");
    plan_fn=find_callable("빌드계획::생성");
    Function *step=functions+update_fn,*plan=functions+plan_fn;
    Type state=functions[start_fn].result,ints=compound_type(F_LIST,TY_INTEGER,0);
    require_generator(step->params==2 && plan->params==4);
    chunk_type=step->inputs[1]->declared;
    require_generator(types[chunk_type].family==F_FILE_CHUNK && step->inputs[0]->declared==state &&
                      plan->inputs[0]->declared==state && plan->inputs[1]->declared==TY_BOOLEAN &&
                      plan->inputs[2]->declared==TY_TEXT && plan->inputs[3]->declared==ints);
    require_generator(types[step->result].family==F_RESULT && types[step->result].first==state &&
                      types[plan->result].family==F_RESULT && types[plan->result].second==types[step->result].second);
    Type result=types[plan->result].first;
    record_layout(types[plan->result].second,3,(const char*[]){"code","byteOffset","line"},
                  (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER});
    record_layout(result,2,(const char*[]){"expression","flow"},NULL);
    Type expr=core_records[result].fields[0],flow=core_records[result].fields[1];
    require_generator(types[expr].family==F_LIST && types[flow].family==F_LIST);
    record_layout(types[expr].first,3,(const char*[]){"op","route","word"},(Type[]){TY_TEXT,ints,TY_TEXT});
    record_layout(types[flow].first,2,(const char*[]){"op","args"},(Type[]){TY_TEXT,ints});
    check_reader(state,types[step->result].second);
    fold_require_pure((int[]){start_fn,update_fn,finish_fn,plan_fn,fields_fn,annotations_fn,tree_fn},
                      fields_fn<0?4:annotations_fn<0?5:7);
    gc_begin();
    atexit(cleanup);
}
static int generator_index(Value v,unsigned limit) {
    unsigned value=0;
    require_generator(v.type==TY_INTEGER && num_bounded_unsigned(v.number,limit,&value));
    return (int)value;
}
/* The generator verifies lists of records and text before reading them.
   These never have packed integer leaves. Only a page tree needs traversal. */
#ifdef OMNIS_PAGED_LISTS
#define generator_object list_item
#else
#define generator_object(list,index) ((list).storage->items[index])
#endif
static void send_commands(Value list,int expression,OmCommandSink emit,void *context);
#include "word_vm.inc"
static void send_commands(Value list,int expression,OmCommandSink emit,void *context) {
    for(unsigned i=0;i<list.length;i++) {
        Value *fields=generator_object(list,i).storage->items;
        Value args=fields[1];
        require_generator(args.length<=(expression?128u:3u));
        int indices[128];
        for(unsigned j=0;j<args.length;++j) indices[j]=generator_index(list_item(args,j),INT_MAX);
        emit(context,fields[0].text,indices,(int)args.length,expression?fields[2].text:NULL);
    }
}
static void generate(const OmScan *scan,const char *text,size_t bytes,const char *form,const int *shape,int count,
                     OmCommandSink emit,OmErrorSink fail,void *context) {
    Value args[4]={0},answer={0};
    GcRoot keep;
    gc_push(&keep,args,4);
    if(scan) args[0]=restore_words(scan);
    else answer=read_statement(text,bytes,args);
    if(answer.tag!=V_ERR) {
        args[1]=(Value){.type=TY_BOOLEAN,.boolean=scan!=NULL || text!=NULL};
        args[2]=(Value){.type=TY_TEXT,.text=form};
        args[3]=(Value){.type=functions[plan_fn].inputs[3]->declared};
        for(int i=0;i<count;++i) {
            int n=shape[i];
            Number number={.sign=(n>0)-(n<0),.word=1,.n=(unsigned)abs(n),.d=1};
            args[3]=append_list(args[3],(Value){.type=TY_INTEGER,.number=number});
        }
        steps=0; obc_dispatches=0;
        answer=run_core_args(plan_fn,args,(int[]){0,1,2,3});
    }
    Value payload=unwrap(answer);
    if(answer.tag==V_ERR) {
        Value *fields=payload.storage->items;
        int line=generator_index(fields[2],INT_MAX);
        require_generator(line>0);
        fail(context,fields[0].text,line);
    } else {
        require_generator(answer.tag==V_OK);
        send_commands(payload.storage->items[0],1,emit,context);
        send_commands(payload.storage->items[1],0,emit,context);
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}
void om_generate_statement(const char *text,size_t bytes,const char *form,const int *shape,int count,
                           OmCommandSink emit,OmErrorSink fail,void *context) {
    generate(NULL,text,bytes,form,shape,count,emit,fail,context);
}
void om_generate_checked(const OmScan *scan,const char *form,const int *shape,int count,
                         OmCommandSink emit,OmErrorSink fail,void *context) {
    generate(scan,NULL,0,form,shape,count,emit,fail,context);
}

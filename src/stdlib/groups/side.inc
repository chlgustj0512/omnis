/* A permutation over the already verified result array. Project code, values,
   names, input strings and requested answers are not part of the grouping VM. */
#include "groups_data.h"

static void example_groups(Buffer *out,RevisionSample *sample,const int *flags,int expected_groups,int changed) {
    const int n=sample->calls.count;
    Buffer keys={0};
    goal_fields(&keys,n,sample->ids);
    example_next_image();
    const char *code=(const char *)om_groups_program;
    if(!equal(revision_hash(code,sizeof(om_groups_program)),OM_GROUPS_DIGEST))
        om_fail("E_COMPONENT","모으기 프로그램 지문이 다릅니다.");
    load_obc(code,sizeof(om_groups_program));
    int fn=find_callable("모으기::위치");
    fold_require_pure(&fn,1);
    if(functions[fn].params!=1) om_fail("E_INTERNAL","모으기 입력 계약이 다릅니다.");
    Expr *data[]={entry_data(keys.data,functions[fn].inputs[0]->declared)};
    Value args[1]={0};
    (void)prepare_entry(fn,1,args,data);
    Value result=run_prepared_entry(fn,1,args,(int[]){0});
    core_require(result.tag==V_OK);
    Value groups=unwrap(result);
    /* The independently counted distinct ids plus coverage and homogeneity
       guarantee exactly one group per stable id. Also enforce stable order. */
    core_require(groups.length==(unsigned)expected_groups);
    unsigned first=0,used=0;
    int touched=0;
    unsigned char seen[OM_ITEM_LIMIT]={0};
    append(out,",\"groupingSha256\":");json_string(out,OM_GROUPS_DIGEST);
    append(out,",\"groups\":[");
    for(unsigned g=0;g<groups.length;++g) {
        Value indices=groups.storage->items[g];
        core_require(indices.length>0&&indices.length<=(unsigned)n-used);
        unsigned prev=0,first_change=0,diff=0;
        const char *id=NULL;
        for(unsigned j=0;j<indices.length;++j) {
            unsigned row=0;
            Value cell=indices.storage->items[j];
            core_require(cell.type==TY_INTEGER&&num_bounded_unsigned(cell.number,(unsigned)n,&row)&&row>prev);
            unsigned k=row-1;
            core_require(!seen[k]);
            seen[k]=1; used++;
            if(!j) {
                core_require(row>first);
                first=row;
                id=sample->ids[k];
                if(g) append(out,",");
                append(out,"{\"id\":");json_string(out,id);
                append(out,",\"entry\":");json_string(out,sample->calls.rows[k].entry);
                append(out,",\"cases\":[");
            } else {
                core_require(equal(sample->ids[k],id));
                append(out,",");
            }
            char ordinal[16];
            snprintf(ordinal,sizeof(ordinal),"%u",row);
            append(out,ordinal);
            if(flags[k]) {
                ++diff;
                if(!first_change) first_change=row;
            }
            prev=row;
        }
        append(out,"]");
        write_flow_index(out,"changedCases",(int)diff);
        if(first_change) {
            write_flow_index(out,"firstChangedCase",(int)first_change);
            touched++;
        }
        append(out,"}");
    }
    core_require(used==(unsigned)n&&touched==changed);
    append(out,"]");
}

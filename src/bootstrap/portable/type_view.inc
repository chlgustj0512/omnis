/* Read-only graph of the checked type section. An edge names an image-local
   type. A field may refer forward or point back to its containing record. */
static void type_view_int(Buffer *b,const char *name,int v) {
    append(b,",\"");append(b,name);append(b,"\":");integer_text(b,v);
}
static void profile_types(Buffer *b,const char *image) {
    const TypeTrace *x=&type_trace;
    obc_expect(om_types_ready() && x->words && x->table.total==type_count);
    append(b,",\"typeTable\":{\"reader\":\"omnis\"");
    type_view_int(b,"offset",(int)(x->start-(const unsigned char *)image));
    type_view_int(b,"bytes",x->length);
    type_view_int(b,"words",x->words);
    type_view_int(b,"chunks",x->chunks);
    append(b,",\"builtins\":[");
    for(int t=1;t<FIRST_COMPOUND;++t) {
        if(t>1) append(b,",");
        json_string(b,types[t].spelling);
    }
    append(b,"],\"rows\":[");
    for(Type t=FIRST_COMPOUND;t<type_count;++t) {
        if(t>FIRST_COMPOUND) append(b,",");
        TypeInfo h=types[t];
        append(b,"{\"type\":");integer_text(b,t);
        type_view_int(b,"offset",x->offsets[t]);
        type_view_int(b,"bytes",x->offsets[t+1]-x->offsets[t]);
        append(b,",\"family\":");json_string(b,h.family==F_PLAIN?"machine":family_words[h.family]);
        if(h.family==F_PLAIN) {
            type_view_int(b,"width",bit_width(t)?bit_width(t):abs(fixed_bits[t]));
            if(fixed(t)) { append(b,",\"signed\":");append(b,profile_bool(fixed_bits[t]<0)); }
        } else if(h.family==F_RECORD) {
            Node *r=record_decls[t];
            append(b,",\"name\":");json_string(b,r->name);
            if(r->module) {
                append(b,",\"module\":");json_string(b,r->module);
                type_view_int(b,"scope",r->visibility+1);
            }
            if(decoded_profile.version==3) type_view_int(b,"origin",r->document_index);
            append(b,",\"fields\":[");
            for(Node *f=r->child;f;f=f->next) {
                if(f!=r->child) append(b,",");
                append(b,"[");json_string(b,f->name);append(b,",");integer_text(b,f->declared);append(b,"]");
            }
            append(b,"]");
        } else {
            if(h.first) type_view_int(b,"first",h.first);
            if(h.second) type_view_int(b,"second",h.second);
            if(h.family==F_ARRAY) type_view_int(b,"length",(int)array_lengths[t]);
        }
        append(b,"}");
    }
    append(b,"]}");
}

/* Indices here name this verified image, not an editable source address.
   Preserve the order and boundary of arguments and other local variables. */
static void profile_functions(Buffer *b,const char *image) {
    const TypeTrace *x=&header_trace;
    obc_expect(om_headers_ready() && x->words && x->table.total==function_count);
    append(b,",\"functionTable\":{\"reader\":\"omnis\"");
    type_view_int(b,"offset",(int)(x->start-(const unsigned char *)image));
    type_view_int(b,"bytes",x->length);
    type_view_int(b,"words",x->words);
    type_view_int(b,"chunks",x->chunks);
    append(b,",\"rows\":[");
    for(int j=0;j<function_count;++j) {
        const CoreFunction *f=core_functions+j;
        const Node *n=f->source;
        if(j) append(b,",");
        append(b,"{\"slot\":");integer_text(b,j+1);
        type_view_int(b,"offset",x->offsets[j]);
        type_view_int(b,"bytes",x->offsets[j+1]-x->offsets[j]);
        append(b,",\"name\":");json_string(b,n->name);
        if(n->module) {
            append(b,",\"module\":");json_string(b,n->module);
            type_view_int(b,"scope",n->visibility+1);
        }
        type_view_int(b,"origin",n->document_index);
        type_view_int(b,"unit",n->unit);
        append(b,",\"path\":");json_string(b,n->path_text);
        type_view_int(b,"line",n->line);
        if(n->id) { append(b,",\"id\":");json_string(b,n->id); }
        type_view_int(b,"result",f->result);
        append(b,",\"inputs\":[");
        for(int i=0;i<f->params;++i) {
            if(i) append(b,",");
            integer_text(b,f->locals[i]);
        }
        append(b,"],\"locals\":[");
        for(int i=f->params;i<f->slots;++i) {
            if(i>f->params) append(b,",");
            integer_text(b,f->locals[i]);
        }
        append(b,"]");
        type_view_int(b,"iterators",f->iterators);
        type_view_int(b,"instructions",f->count);
        append(b,"}");
    }
    append(b,"]}");
}

/* The program receives data only. The host owns all paths, hashes and grants.
   Stage the complete byte stream under an exclusive handle. Never replace. */
#include "transform_contract.inc"
_Static_assert(STREAM_INPUTS+1<=MAX_FILE_GRANTS,"reserve a separate verification grant");
typedef struct {
    BCRYPT_HASH_HANDLE hash;
    const char *location;
    uint64_t length,used,chunks;
} StreamSource;
static struct {
    BCRYPT_ALG_HANDLE alg;
    StreamSource sources[STREAM_INPUTS];
    BCRYPT_HASH_HANDLE output,check;
    HANDLE stage,copy;
} stream_io;

static void stream_cleanup(void) {
    if(stream_io.stage) {
        FILE_DISPOSITION_INFO drop={TRUE};
        SetFileInformationByHandle(stream_io.stage,FileDispositionInfo,&drop,sizeof(drop));
        CloseHandle(stream_io.stage);
    }
    for(int i=0;i<STREAM_INPUTS;i++)
        if(stream_io.sources[i].hash) BCryptDestroyHash(stream_io.sources[i].hash);
    if(stream_io.output) BCryptDestroyHash(stream_io.output);
    if(stream_io.check) BCryptDestroyHash(stream_io.check);
    if(stream_io.alg) BCryptCloseAlgorithmProvider(stream_io.alg,0);
}
static volatile LONG stream_interrupted;
static BOOL WINAPI stream_interrupt(DWORD signal) {
    if(signal!=CTRL_C_EVENT&&signal!=CTRL_BREAK_EVENT) return FALSE;
    InterlockedExchange(&stream_interrupted,1);
#ifdef OMNIS_ROW_REVIEW
    row_interrupt(signal); /* Also observed on each refill of a long record. */
#endif
    return TRUE;
}
static void stream_cancel(void) {
    if(InterlockedCompareExchange(&stream_interrupted,0,0))
        om_fail("E_STREAM_CANCELLED","사본 만들기를 취소했습니다.");
}
static void stream_begin_hash(BCRYPT_HASH_HANDLE *hash) {
    if(BCryptCreateHash(stream_io.alg,hash,NULL,0,NULL,0,0))
        om_fail("E_RESOURCE","파일 지문을 시작할 수 없습니다.");
}
static void stream_feed(BCRYPT_HASH_HANDLE hash,const char *s,DWORD n) {
    if(n&&BCryptHashData(hash,(PUCHAR)s,n,0))
        om_fail("E_RESOURCE","파일 지문을 갱신할 수 없습니다.");
}
static void stream_digest(BCRYPT_HASH_HANDLE hash,char text[65]) {
    unsigned char bytes[32];
    if(BCryptFinishHash(hash,bytes,sizeof(bytes),0))
        om_fail("E_RESOURCE","파일 지문을 마칠 수 없습니다.");
    for(size_t k=0;k<sizeof(bytes);++k) snprintf(text+2*k,3,"%02x",(unsigned)bytes[k]);
}
static wchar_t *stream_absolute(const wchar_t *path) {
    DWORD size=GetFullPathNameW(path,0,NULL,NULL);
    if(!*path||!size||size>32768) om_fail("E_STREAM_PATH","경로를 확인하세요.");
    wchar_t *full=om_alloc(size*sizeof(wchar_t));
    DWORD length=GetFullPathNameW(path,size,full,NULL);
    if(!length||length>=size) om_fail("E_STREAM_PATH","전체 경로를 확인할 수 없습니다.");
    return full;
}
static wchar_t *stream_destination(const wchar_t *path) {
    wchar_t *full=stream_absolute(path);
    size_t count=wcslen(full);
    if(count<4||full[1]!=L':'||full[2]!=L'\\'||wcschr(full+2,L':')||
       full[count-1]==L'.'||full[count-1]==L' '||full[count-1]==L'\\')
        om_fail("E_STREAM_PATH","사본은 일반 드라이브의 새 파일을 지정하세요.");
    return full;
}
static FILE_RENAME_INFO *stream_stage(wchar_t *full,DWORD *record_size) {
    size_t count=wcslen(full);
    if(GetFileAttributesW(full)!=INVALID_FILE_ATTRIBUTES)
        om_fail("E_STREAM_EXISTS","기존 파일은 바꾸지 않습니다.");
    *record_size=(DWORD)(sizeof(FILE_RENAME_INFO)+count*sizeof(wchar_t));
    FILE_RENAME_INFO *dest=om_alloc(*record_size);
    dest->ReplaceIfExists=FALSE;
    dest->FileNameLength=(DWORD)(count*sizeof(wchar_t));
    memcpy(dest->FileName,full,dest->FileNameLength);
    wcsrchr(full,L'\\')[1]=0;
    wchar_t *temp=wide(join_text(utf8(full),".omnis-",fresh_uuid()));
    HANDLE file=CreateFileW(temp,GENERIC_READ|GENERIC_WRITE|DELETE,0,NULL,CREATE_NEW,
                            FILE_ATTRIBUTE_NORMAL,NULL);
    if(file==INVALID_HANDLE_VALUE) om_fail("E_STREAM_OPEN","사본 준비에 실패했습니다 (Win32 %lu).",GetLastError());
    stream_io.stage=file;
    FILE_DISPOSITION_INFO drop={TRUE};
    if(!SetFileInformationByHandle(file,FileDispositionInfo,&drop,sizeof(drop)))
        om_fail("E_STREAM_OPEN","임시 파일의 실패 시 정리를 준비할 수 없습니다.");
    return dest;
}
static uint64_t stream_length(HANDLE file) {
    LARGE_INTEGER size;
    if(!GetFileSizeEx(file,&size)||size.QuadPart<0)
        om_fail("E_FILE_GRANT","입력 크기를 확인할 수 없습니다.");
    return (uint64_t)size.QuadPart;
}
static void stream_read(HANDLE file,char *s,DWORD size) {
    while(size) {
        DWORD got=0;
        if(!ReadFile(file,s,size,&got,NULL)||!got)
            om_fail("E_STREAM_READ","파일 내용이 예상보다 짧거나 읽을 수 없습니다.");
        size-=got; s+=got;
    }
}
static void stream_emit(DriverKind mode,const char *s,DWORD n) {
    if(stream_io.output) stream_feed(stream_io.output,s,n);
    if(mode==STREAM_PLAN) return;
    while(n) {
        DWORD used=0;
        if(mode==STREAM_SAVE) {
            if(!WriteFile(stream_io.stage,s,n,&used,NULL)||!used)
                om_fail("E_STREAM_WRITE","사본 기록을 마치지 못했습니다.");
        } else {
            char check[8192];
            used=n<sizeof(check)?n:(DWORD)sizeof(check);
            stream_read(stream_io.copy,check,used);
            if(memcmp(check,s,used)) om_fail("E_STREAM_MISMATCH","사본 내용이 일치하지 않습니다.");
        }
        s+=used; n-=used;
    }
}
static void stream_publish(FILE_RENAME_INFO *dest,DWORD size,uint64_t left,const char *expected) {
    HANDLE file=stream_io.stage;
    LARGE_INTEGER zero={0};
    if(!FlushFileBuffers(file)||stream_length(file)!=left||!SetFilePointerEx(file,zero,NULL,FILE_BEGIN))
        om_fail("E_STREAM_FLUSH","사본을 다시 읽기 위해 준비하지 못했습니다.");
    stream_begin_hash(&stream_io.check);
    while(left) {
        stream_cancel();
        char buf[16384];
        DWORD n=left<sizeof(buf)?(DWORD)left:(DWORD)sizeof(buf);
        stream_read(file,buf,n); stream_feed(stream_io.check,buf,n);
        left-=n;
    }
    char actual[65];
    stream_digest(stream_io.check,actual);
    if(!equal(actual,expected)) om_fail("E_STREAM_MISMATCH","다시 읽은 사본의 내용이 다릅니다.");
    stream_cancel();
    FILE_DISPOSITION_INFO keep={FALSE};
    if(!SetFileInformationByHandle(file,FileDispositionInfo,&keep,sizeof(keep))||
       !SetFileInformationByHandle(file,FileRenameInfo,dest,size))
        om_fail("E_STREAM_PUBLISH","새 이름으로 사본을 확정하지 못했습니다 (Win32 %lu).",GetLastError());
    stream_io.stage=NULL;
    if(!CloseHandle(file)) om_fail("E_STREAM_CLOSE","사본 확정 후 닫기 실패. verify-stream으로 대조하세요.");
}
/* A chunk carries its byte length. Only text uses text_bytes. For a
   computed sequence, visit the checked values in order regardless of the
   list representation. Never publish an in-memory Value array as bytes. */
static uint64_t stream_write_value(DriverKind mode,Value emission,uint64_t written) {
    unsigned bytes=emission.type==TY_TEXT?text_bytes(emission):emission.length;
    if(bytes>INT64_MAX-written) om_fail("E_RESOURCE","출력 파일이 너무 큽니다.");
    if(sequence_type(emission.type)) {
        unsigned char block[FOLD_CHUNK_BYTES];
        for(unsigned offset=0;offset<bytes;) {
            stream_cancel();
            unsigned n=bytes-offset;
            if(n>sizeof(block)) n=(unsigned)sizeof(block);
            for(unsigned j=0;j<n;++j) {
                unsigned part;
                if(!num_bounded_unsigned(list_item(emission,offset+j).number,255,&part))
                    om_fail("E_BYTE_RANGE","출력 바이트는 0 이상 255 이하여야 합니다.");
                block[j]=(unsigned char)part;
            }
            stream_emit(mode,(const char *)block,n);
            offset+=n;
        }
    } else if(bytes) stream_emit(mode,emission.text,bytes);
    return written+bytes;
}
static void stream_open_inputs(wchar_t **paths,int sources,int selective,int exact) {
    tool_document_location("<원본 열기>");
    for(int i=0;i<sources;i++) {
        wchar_t *absolute=stream_absolute(paths[2*i]);
        char *name=utf8(absolute);
        stream_io.sources[i].location=revision_hash(name,strlen(name));
        HANDLE file=file_open_grant(i,absolute,FILE_SHARE_READ);
        /* A source list has already resolved the physical name. Check the
           handle that will supply the bytes, even after a directory move. */
        if(exact) {
            size_t n=wcslen(absolute);
            wchar_t *actual=om_alloc((n+1)*sizeof(*actual));
            if(GetFinalPathNameByHandleW(file,actual,(DWORD)n+1,FILE_NAME_NORMALIZED)!=n ||
               wcscmp(actual,absolute)) {
                tool_document_location(name);
                om_fail("E_INPUT_PATH","검색할 원문 파일의 실제 위치가 달라졌습니다.");
            }
        }
        uint64_t size=stream_length(file);
        if(i&&!selective&&size!=stream_io.sources[0].length)
            om_fail("E_STREAM_LENGTH","원본 1과 %d의 바이트 수가 다릅니다.",i+1);
        stream_io.sources[i].length=size;
        stream_begin_hash(&stream_io.sources[i].hash);
    }
}
/* An empty file has exactly one final, zero-byte delivery. Selecting a
   finished input again, or stopping with any unread input, is an error. */
static int stream_done(int index) {
    StreamSource *s=stream_io.sources+index;
    return s->chunks&&s->used==s->length;
}
static int stream_next(Value request,int sources) {
    unsigned next;
    if(!num_bounded_unsigned(request.number,(unsigned)sources,&next))
        om_fail("E_STREAM_NEXT","다음 원본 번호는 1~%d이고 모두 읽은 뒤에는 0입니다.",sources);
    if(next&&stream_done((int)next-1))
        om_fail("E_STREAM_NEXT","이미 마지막 조각을 건넨 원본 %u을 다시 요청했습니다.",next);
    if(!next) for(int i=0;i<sources;++i)
        if(!stream_done(i)) om_fail("E_STREAM_NEXT","원본 %d을 끝까지 읽기 전에 종료했습니다.",i+1);
    return (int)next;
}
/* A zero selector is the existing aligned protocol. In selected mode
   inactive positions carry none. The flag belongs to the delivered file. */
static int stream_round(Value *args,Function *step,int entry,int sources,int selected) {
    int index=selected?selected-1:0;
    StreamSource *source=stream_io.sources+index;
    uint64_t left=source->length-source->used;
    DWORD n=left<FOLD_CHUNK_BYTES?(DWORD)left:FOLD_CHUNK_BYTES;
    fold_entry_buffers(entry,n?n:1,selected?1:sources);
    for(int i=0;i<sources;i++) {
        Type t=step->inputs[1+i]->declared;
        Value value={.type=t};
        if(selected&&index!=i) value.tag=V_NONE;
        else {
            StreamSource *s=stream_io.sources+i;
            char *data=om_alloc(n?n:1);
            stream_read(host_files.grants[i],data,n);
            stream_feed(s->hash,data,n);
            s->used+=n; ++s->chunks;
            if(selected) { value.tag=V_SOME; value.inline_type=types[t].first; }
            value.text=data; value.length=n;
        }
        args[1+i]=value;
    }
    int last=stream_done(index);
    args[sources+1]=(Value){.type=TY_BOOLEAN,.boolean=last};
    return last;
}
static void stream_open_copy(int sources,const wchar_t *path) {
    stream_io.copy=file_open_grant(sources,path,FILE_SHARE_READ);
    BY_HANDLE_FILE_INFORMATION a,b;
    if(!GetFileInformationByHandle(stream_io.copy,&b))
        om_fail("E_STREAM_COPY","사본을 확인할 수 없습니다.");
    for(int i=0;i<sources;i++)
        if(!GetFileInformationByHandle(host_files.grants[i],&a)||
           (a.dwVolumeSerialNumber==b.dwVolumeSerialNumber&&a.nFileIndexHigh==b.nFileIndexHigh&&a.nFileIndexLow==b.nFileIndexLow))
            om_fail("E_STREAM_COPY","모든 원본과 구별되는 사본이 필요합니다.");
}

/* Retain v1 and v2 ticket bytes. Version 3 also binds per-source progress,
   including the difference between an empty input and one not yet selected. */
static void stream_plan(Buffer *plan,int sources,const char *image,const char *config,
                        int selective,uint64_t written,uint64_t chunks,const char *summary,char after[65]) {
    char before[65],header[768];
    stream_digest(stream_io.output,after);
    int len;
    if(sources==1) {
        stream_digest(stream_io.sources[0].hash,before);
        len=snprintf(header,sizeof(header),"{\"format\":\"omnis-stream/1\",\"imageSha256\":\"%s\","
            "\"callSha256\":\"%s\",\"sourcePathSha256\":\"%s\",\"inputSha256\":\"%s\",\"outputSha256\":\"%s\","
            "\"inputBytes\":%llu,\"outputBytes\":%llu,\"chunks\":%llu,\"summary\":",image,config,
            stream_io.sources[0].location,before,after,(unsigned long long)stream_io.sources[0].used,(unsigned long long)written,
            (unsigned long long)chunks);
    } else {
        len=snprintf(header,sizeof(header),"{\"format\":\"omnis-stream/%d\",\"imageSha256\":\"%s\","
                     "\"callSha256\":\"%s\",\"inputs\":[",selective?3:2,image,config);
        core_require(len>0&&(size_t)len<sizeof(header));
        append(plan,header);
        for(int i=0;i<sources;i++) {
            StreamSource *source=stream_io.sources+i;
            stream_digest(source->hash,before);
            len=snprintf(header,sizeof(header),"%s{\"sourcePathSha256\":\"%s\",\"inputSha256\":\"%s\","
                         "\"inputBytes\":%llu",i?",":"",source->location,before,(unsigned long long)source->used);
            core_require(len>0&&(size_t)len<sizeof(header));
            append(plan,header);
            if(selective) {
                snprintf(header,sizeof(header),",\"chunks\":%llu",(unsigned long long)source->chunks);
                append(plan,header);
            }
            append(plan,"}");
        }
        len=snprintf(header,sizeof(header),"],\"outputSha256\":\"%s\",\"outputBytes\":%llu,"
                     "\"chunks\":%llu,\"summary\":",after,(unsigned long long)written,(unsigned long long)chunks);
    }
    core_require(len>0&&(size_t)len<sizeof(header));
    append(plan,header); json_string(plan,summary); append(plan,"}");
}

static char *stream_confirm(Buffer plan,const wchar_t *expected) {
    char *ticket=revision_hash(plan.data,plan.length);
    if(expected&&!equal(ticket,utf8(expected)))
        om_fail("E_STREAM_STALE","원본이나 변경 조건이 다릅니다. 미리보기부터 다시 실행하세요.");
    return ticket;
}
static int stream_reply(DriverKind mode,Buffer plan,const char *ticket) {
    if(file_release_grants()) om_fail("E_FILE_GRANT_CLOSE","원본 닫기 실패. 사본이 있으면 다시 대조하세요.");
    if(printf("{\"action\":\"%s\",\"ticket\":\"%s\",\"plan\":%s}\n",
              mode==STREAM_PLAN?"plan":mode==STREAM_SAVE?"save":"verify",ticket,plan.data)<0||fflush(stdout))
        om_fail("E_IO","처리 결과를 출력할 수 없습니다.");
    return 0;
}

/* A computed result is already in memory. Bind the intended absolute path
   as well as the bytes before opening even a temporary output. Visit the
   same value again for save/verify, without running the program twice. */
static int stream_result(DriverKind mode,int entry,Expr **literals,int *slots,Type output,
                         const char *image,const char *config,const wchar_t *path,const wchar_t *expected) {
    wchar_t *full=stream_destination(path);
    const char *name=utf8(full);
    const char *location=revision_hash(name,strlen(name));
    Value args[MAX_PARAMS]={0};
    prepare_entry(entry,1,args,literals);
    Value value=run_prepared_entry(entry,1,args,slots);
    stream_cancel();
    if(types[value.type].family==F_RESULT) {
        if(value.tag==V_ERR) {
            Buffer reason={0};
            render_value(&reason,unwrap(value),1);
            om_fail("E_STREAM_RESULT","%s",reason.data);
        }
        core_require(value.tag==V_OK);
        value=unwrap(value);
    }
    core_require(value.type==output);
    uint64_t bytes=stream_write_value(STREAM_PLAN,value,0);
    char after[65],header[512];
    stream_digest(stream_io.output,after);
    BCryptDestroyHash(stream_io.output);
    stream_io.output=NULL;
    int n=snprintf(header,sizeof(header),"{\"format\":\"omnis-output/1\",\"imageSha256\":\"%s\","
                   "\"callSha256\":\"%s\",\"outputPathSha256\":\"%s\",\"outputSha256\":\"%s\","
                   "\"outputBytes\":%llu",image,config,location,after,(unsigned long long)bytes);
    core_require(n>0&&(size_t)n<sizeof(header));
    Buffer plan={0};
    append(&plan,header);
    if(output==TY_TEXT&&bytes<=4096) {
        append(&plan,",\"preview\":");
        json_string(&plan,value.text);
    }
    append(&plan,"}");
    tool_document_location("<결과 저장>");
    char *ticket=stream_confirm(plan,expected);
    stream_cancel();
    if(mode!=STREAM_PLAN) {
        DWORD size=0;
        FILE_RENAME_INFO *dest=NULL;
        if(mode==STREAM_SAVE) dest=stream_stage(full,&size);
        else stream_open_copy(0,full);
        stream_write_value(mode,value,0);
        if(mode==STREAM_SAVE) stream_publish(dest,size,bytes,after);
        else if(stream_length(stream_io.copy)!=bytes)
            om_fail("E_STREAM_MISMATCH","사본 길이가 일치하지 않습니다.");
    }
    return stream_reply(mode,plan,ticket);
}

/* Only application results reach this point. An early error describes
   the consumed input and accepted output prefixes, never a save ticket. */
static int stream_review_reply(Buffer plan,const char *phase,int failed) {
    if(file_release_grants()) om_fail("E_FILE_GRANT_CLOSE","원본 닫기 실패.");
    printf("{\"format\":\"omnis-stream-review/1\",\"phase\":\"%s\",\"status\":\"%s\",\"plan\":%s",
           phase,failed?"err":"ok",plan.data);
    if(fold_usage.enabled) fold_usage_emit(equal(phase,"finish"));
    if(puts("}")==EOF||fflush(stdout)||ferror(stdout)) om_fail("E_IO","처리 결과를 출력할 수 없습니다.");
    return 0;
}

#ifdef OMNIS_ROW_REVIEW
/* Start and step carry state. Finish can carry a summary instead. Consume
   the output while the callback result is live, before collecting it. */
static Value stream_row_pair(DriverKind mode,Value pair,Type output,uint64_t *written) {
    core_require(pair.storage->items[1].type==output);
    *written=stream_write_value(mode,pair.storage->items[1],*written);
    return pair.storage->items[0];
}

/* Use the fold-rows decoder and the stream publisher in the same runtime.
   Each successful read (including the header) pays for exactly one call.
   Keep the decoder buffer and carried state rooted, never the whole table. */
static int stream_table(DriverKind mode,int *entries,Expr **literals,int *slots,Type output,
                        const char *image,const char *config,char separator,
                        const wchar_t *path,const wchar_t *expected) {
    StreamSource *source=stream_io.sources;
    RowInput in={.file=host_files.grants[0],.size=source->length,.limit=ROW_MAX_BYTES,
                 .separator=separator,.input_hash=source->hash};
    Type list=functions[entries[0]].inputs[0]->declared;
    int review=!path;
    DWORD size=0;
    FILE_RENAME_INFO *dest=NULL;
    char target[96]="";
    if(!review) {
        wchar_t *full=stream_destination(path);
        const char *name=utf8(full);
        snprintf(target,sizeof(target),"\"outputPathSha256\":\"%s\",",revision_hash(name,strlen(name)));
        if(mode==STREAM_SAVE) dest=stream_stage(full,&size);
        if(mode==STREAM_VERIFY) stream_open_copy(1,full);
    }
    Value args[MAX_PARAMS]={0};
    prepare_entry(entries[0],1,args,literals);
    GcRoot keep,field;
    gc_push(&keep,args,MAX_PARAMS);
    gc_push(&field,&in.field,1);
    uint64_t written=0;
    const char *phase;
    Value result;
    for(;;) {
        stream_cancel();
        int data=in.rows!=0;
        fold_observe(FOLD_BEGIN,data?in.rows-1:0);
        if(data) gc_safe();
        if(!row_next(&in,args+data,list)) {
            if(!in.rows) om_fail("E_ROWS_HEADER","표의 첫 줄이 필요합니다.");
            phase="finish";
            fold_entry_room(entries[2],0);
            result=fold_call(entries[2],args);
            if(result.tag==V_ERR&&!review) om_fail("E_STREAM_RESULT","표 처리 완료. %s",unwrap(result).text);
            break;
        }
        phase=data?"step":"start";
        result=row_call(&in,entries[data],args,slots);
        if(result.tag==V_ERR&&!review)
            om_fail("E_STREAM_RESULT","표의 %llu번째 기록. %s",(unsigned long long)in.rows,unwrap(result).text);
        if(result.tag==V_OK) {
            /* Attribute a copy mismatch to this record. */
            row_location(in.rows);
            Value state=stream_row_pair(mode,unwrap(result),output,&written);
            memset(args,0,sizeof(args));
            args[0]=state;
        }
        fold_observe(data?FOLD_STEP:FOLD_START,in.rows-1);
        if(result.tag!=V_OK) break;
    }
    core_require(result.tag==V_ERR||result.tag==V_OK);
    int failed=result.tag==V_ERR;
    Value summary=unwrap(result);
    if(!failed&&summary.type!=TY_TEXT) {
        tool_document_location("<표 마감>");
        stream_cancel();
        summary=stream_row_pair(mode,summary,output,&written);
    }
    core_require(summary.type==TY_TEXT);
    if(equal(phase,"finish")) fold_observe(FOLD_FINISH,in.rows-1);
    /* A callback error still points at the actual return site. Decode,
       resource and I/O faults continue to abort without a review. */
    if(!failed) tool_document_location("<표 저장>");
    gc_pop(&field);
    gc_pop(&keep);
    fold_collect_result(summary);
    stream_cancel();
    if((!failed&&in.consumed!=in.size)||stream_length(in.file)!=in.size)
        om_fail("E_STREAM_INPUT","표의 크기가 바뀌었거나 모두 읽지 못했습니다.");
    if(mode==STREAM_VERIFY&&stream_length(stream_io.copy)!=written)
        om_fail("E_STREAM_MISMATCH","사본 길이가 일치하지 않습니다.");
    char before[65],after[65],header[768];
    /* Include only the consumed part of the final read, even on failure. */
    row_add(in.input_hash,in.bytes,in.next);
    stream_digest(source->hash,before);
    stream_digest(stream_io.output,after);
    int n=snprintf(header,sizeof(header),"{\"format\":\"%s\",\"imageSha256\":\"%s\","
            "\"callSha256\":\"%s\",\"separator\":\"%s\",\"sourcePathSha256\":\"%s\",\"inputSha256\":\"%s\","
            "%s\"outputSha256\":\"%s\",\"inputBytes\":%llu,\"outputBytes\":%llu,"
            "\"rows\":%llu,\"columns\":%u,\"summary\":",review?"omnis-rows-review/1":"omnis-rows/1",
            image,config,separator==','?"csv":"tsv",source->location,before,target,after,
            (unsigned long long)in.consumed,(unsigned long long)written,(unsigned long long)(in.rows-1),in.width);
    core_require(n>0&&(size_t)n<sizeof(header));
    Buffer plan={0};
    append(&plan,header); json_string(&plan,summary.text);
    if(failed) {
        append(&plan,",\"failure\":{\"file\":"); json_string(&plan,obc_basename(source_name));
        append(&plan,",\"path\":"); json_string(&plan,current_path);
        if(located_id&&located_file==source_name&&located_path==current_path) {
            append(&plan,",\"id\":"); json_string(&plan,located_id);
        }
        snprintf(header,sizeof(header),",\"line\":%d",current_line); append(&plan,header);
        if(!equal(phase,"finish")) {
            snprintf(header,sizeof(header),",\"record\":%llu",(unsigned long long)in.rows); append(&plan,header);
        }
        append(&plan,"}");
    }
    append(&plan,"}");
    if(review) return stream_review_reply(plan,phase,failed);
    char *ticket=stream_confirm(plan,expected);
    if(mode==STREAM_SAVE) stream_publish(dest,size,written,after);
    return stream_reply(mode,plan,ticket);
}
#endif

static int stream_command(int argc,wchar_t **argv) {
    DriverKind mode=argc>=2?file_driver(argv[1]):DRIVER_NONE;
    if(!stream_driver(mode)) return -1;
    SetConsoleOutputCP(CP_UTF8);
    if(atexit(cleanup)||atexit(file_exit_grants)||atexit(stream_cleanup))
        om_fail("E_RESOURCE","파일 정리를 준비할 수 없습니다.");
    int direct=argc>3&&stream_result_form(mode,argv[3]);
    char separator=argc>3?stream_separator(mode,argv[3]):0;
    int names=direct||separator?4:3,nentries=direct?1:3;
    int sources=0,tail=names+nentries;
    int exact=mode==STREAM_PLAN&&!direct&&!separator&&tail+1<argc&&!wcscmp(argv[tail],L"--read-exact");
    while(!direct&&tail+1<argc&&!wcscmp(argv[tail],exact?L"--read-exact":L"--read-file")) {
        if(!*argv[tail+1]||sources>=STREAM_INPUTS)
            om_fail("E_ARGUMENT","원본마다 파일 이름을 지정하세요 (최대 %d개).",STREAM_INPUTS);
        sources++; tail+=2;
    }
    int review=mode==STREAM_PLAN&&!direct&&argc>tail&&!wcscmp(argv[tail],L"--review-stream");
    int target=direct||(separator&&!review)||mode!=STREAM_PLAN;
    int first=tail+(target?2:0)+(mode==STREAM_PLAN?0:2);
    if(review) {
        ++first;
        if(argc>first&&!wcscmp(argv[first],L"--usage")) { ++first; fold_measure(); }
    }
    int supplied=separator!=0;
    if((!direct&&!sources)||(separator&&sources!=1)||argc<first||(argc-first)%2||(argc-first)/2>MAX_PARAMS-supplied||
       (target&&(wcscmp(argv[tail],L"--out")||!*argv[tail+1]))||
       (mode!=STREAM_PLAN&&(wcscmp(argv[tail+2],L"--expect")||
           wcslen(argv[tail+3])!=64||wcsspn(argv[tail+3],L"0123456789abcdef")!=64)))
        om_fail("E_ARGUMENT","원본, 새 파일, 확인표, 인자 순서를 확인하세요.");
    const char *path=utf8(argv[2]);
    tool_document_location(path);
    size_t size;
    char *program=read_file_bytes(path,ONS_LIMIT,&size);
    if(!obc_input(path,program,size)) om_fail("E_STREAM_PROGRAM","빌드된 프로그램이 필요합니다.");
    char *image=revision_hash(program,size);
#ifndef OMNIS_GENERATOR_EXPORT
    open_standalone_checker(NULL,NULL);
#endif
    load_obc(program,size);
    /* A linked image may leave the loader pointing at its last package. */
    tool_document_location(path);
    Buffer params={0};
    int entries[3],slots[MAX_PARAMS];
    for(int i=0;i<MAX_PARAMS;i++) slots[i]=i;
    for(int i=0;i<nentries;++i) {
        char *name=utf8(argv[i+names]);
        entries[i]=find_callable(name);
        json_string(&params,name); append(&params,"\n");
    }
    Function *start=&functions[entries[0]];
    int count=(argc-first)/2;
    int selective;
    Type output=stream_signature(entries,count,sources,supplied,&selective);
    fold_require_pure(entries,nentries);
    Expr *literals[MAX_PARAMS]={0};
    for(int i=0;i<count;++i) {
        if(wcscmp(argv[first+2*i],L"--arg")) om_fail("E_ARGUMENT","인자마다 --arg를 사용하세요.");
        char *value=utf8(argv[first+2*i+1]);
        json_string(&params,value); append(&params,"\n");
        literals[i+supplied]=entry_data(value,start->inputs[i+supplied]->declared);
    }
    char *config=revision_hash(params.data,params.length);
    if(BCryptOpenAlgorithmProvider(&stream_io.alg,BCRYPT_SHA256_ALGORITHM,NULL,0))
        om_fail("E_RESOURCE","파일 지문을 준비할 수 없습니다.");
    if(!direct) stream_open_inputs(argv+names+nentries+1,sources,selective,exact);
    tool_document_location("<사본 준비>");
    uint64_t chunks=0,written=0;
    stream_begin_hash(&stream_io.output);
    if(!SetConsoleCtrlHandler(stream_interrupt,TRUE)) om_fail("E_STREAM_CANCELLED","취소 처리를 준비할 수 없습니다.");
    const wchar_t *expected=mode==STREAM_PLAN?NULL:argv[tail+3];
    if(direct) return stream_result(mode,entries[0],literals,slots,output,image,config,argv[tail+1],expected);
#ifdef OMNIS_ROW_REVIEW
    if(separator) return stream_table(mode,entries,literals,slots,output,image,config,separator,review?NULL:argv[tail+1],expected);
#endif
    Function *step=&functions[entries[1]];
    DWORD dest_size=0;
    FILE_RENAME_INFO *dest=NULL;
    if(mode==STREAM_SAVE) dest=stream_stage(stream_destination(argv[tail+1]),&dest_size);
    if(mode==STREAM_VERIFY) stream_open_copy(sources,argv[tail+1]);
    Value args[MAX_PARAMS]={0};
    fold_observe(FOLD_BEGIN,0);
    prepare_entry(entries[0],1,args,literals);
    GcRoot keep; gc_push(&keep,args,MAX_PARAMS);
    fold_entry_room(entries[0],0);
    const char *phase="start";
    Value result=fold_call_slots(entries[0],args,slots);
    fold_observe(FOLD_START,0);
    if(result.tag==V_ERR) goto report;
    core_require(result.tag==V_OK);
    memset(args,0,sizeof(args));
    args[0]=unwrap(result);
    phase="step";
    int selected=selective?1:0;
    do {
        stream_cancel();
        fold_observe(FOLD_BEGIN,chunks);
        gc_safe();
        int last=stream_round(args,step,entries[1],sources,selected);
        ++chunks;
        fold_observe(FOLD_READ,chunks);
        result=fold_call_slots(entries[1],args,slots);
        if(result.tag==V_ERR) {
            fold_observe(FOLD_STEP,chunks);
            goto report;
        }
        core_require(result.tag==V_OK);
        Value pair_value=unwrap(result);
        args[0]=pair_value.storage->items[0];
        if(selective) selected=stream_next(pair_value.storage->items[2],sources);
        core_require(pair_value.storage->items[1].type==output);
        written=stream_write_value(mode,pair_value.storage->items[1],written);
        for(int i=1;i<=sources;i++) args[i]=(Value){0};
        fold_observe(FOLD_STEP,chunks);
        if(selective ? selected==0 : last) break;
    } while(1);
    phase="finish";
    fold_observe(FOLD_BEGIN,chunks);
    fold_entry_room(entries[2],0);
    result=fold_call(entries[2],args);
    fold_observe(FOLD_FINISH,chunks);
report:
    core_require(result.tag==V_ERR||result.tag==V_OK);
    Value summary=unwrap(result);
    if(result.tag==V_ERR&&!review)
        om_fail("E_STREAM_RESULT","%s (%llu) %s",phase,(unsigned long long)chunks,summary.text);
    gc_pop(&keep);
    fold_collect_result(summary);
    stream_cancel();
    for(int i=0;i<sources;i++) if(stream_length(host_files.grants[i])!=stream_io.sources[i].length)
        om_fail("E_STREAM_INPUT","원본 %d의 크기가 바뀌었습니다.",i+1);
    if(mode==STREAM_VERIFY&&stream_length(stream_io.copy)!=written)
        om_fail("E_STREAM_MISMATCH","사본 길이가 일치하지 않습니다.");
    char after[65];
    Buffer plan={0};
    stream_plan(&plan,sources,image,config,selective,written,chunks,summary.text,after);
    /* Serializing the application's summary can still exhaust its budget.
       Keep the return site until that value has been fully recorded. */
    tool_document_location("<파일 저장>");
    if(review) return stream_review_reply(plan,phase,result.tag==V_ERR);
    char *ticket=stream_confirm(plan,expected);
    if(mode==STREAM_SAVE) stream_publish(dest,dest_size,written,after);
    return stream_reply(mode,plan,ticket);
}

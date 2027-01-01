/* Exclusive temporary file for streamed output. This adapter owns the
   rename record and file as one unit. No close-and-reopen by pathname.
   A failed close after rename must never remove the published copy. */
typedef struct {
    FileHandle file;
    FILE_RENAME_INFO *name;
    DWORD size;
} FileStage;

static FilePath *file_host_absolute(const FilePath *path) {
    DWORD size=GetFullPathNameW(path,0,NULL,NULL);
    if(!*path||!size||size>32768) return NULL;
    FilePath *full=om_alloc(size*sizeof(*full));
    DWORD length=GetFullPathNameW(path,size,full,NULL);
    return length&&length<size?full:NULL;
}
static FilePath *file_host_copy_path(const FilePath *path) {
    if(!file_host_output_name(path)) return NULL;
    FilePath *full=file_host_absolute(path);
    /* The rename protocol only admits ordinary drive-absolute paths. */
    if(!full||wcslen(full)<4||full[1]!=L':'||full[2]!=L'\\'||!file_host_output_name(full))
        return NULL;
    return full;
}
static int file_host_at(FileHandle file,const FilePath *path) {
    size_t n=wcslen(path);
    FilePath *actual=om_alloc((n+1)*sizeof(*actual));
    return GetFinalPathNameByHandleW(file,actual,(DWORD)n+1,FILE_NAME_NORMALIZED)==n&&!wcscmp(actual,path);
}
static int file_host_distinct(FileHandle copy,const FileHandle *sources,int count) {
    BY_HANDLE_FILE_INFORMATION a,b;
    if(!GetFileInformationByHandle(copy,&b)) return 0;
    for(int i=0;i<count;++i)
        if(!GetFileInformationByHandle(sources[i],&a)||
           (a.dwVolumeSerialNumber==b.dwVolumeSerialNumber&&a.nFileIndexHigh==b.nFileIndexHigh&&
            a.nFileIndexLow==b.nFileIndexLow)) return 0;
    return 1;
}

typedef enum { STAGE_READY, STAGE_EXISTS, STAGE_OPEN, STAGE_DISPOSITION } StageStatus;
static StageStatus file_stage_begin(FileStage *stage,FilePath *full,unsigned *error) {
    if(GetFileAttributesW(full)!=INVALID_FILE_ATTRIBUTES) return STAGE_EXISTS;
    DWORD bytes=(DWORD)(wcslen(full)*sizeof(*full));
    stage->size=(DWORD)sizeof(FILE_RENAME_INFO)+bytes;
    stage->name=om_alloc(stage->size);
    stage->name->ReplaceIfExists=FALSE;
    stage->name->RootDirectory=NULL;
    stage->name->FileNameLength=bytes;
    memcpy(stage->name->FileName,full,bytes+sizeof(*full));
    FilePath *leaf=wcsrchr(full,L'\\')+1,first=*leaf;
    *leaf=0;
    FilePath *temp=wide(join_text(utf8(full),".omnis-",fresh_uuid()));
    *leaf=first;
    HANDLE file=CreateFileW(temp,GENERIC_READ|GENERIC_WRITE|DELETE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(file==INVALID_HANDLE_VALUE) { *error=GetLastError(); return STAGE_OPEN; }
    stage->file=file;
    FILE_DISPOSITION_INFO drop={TRUE};
    if(!SetFileInformationByHandle(file,FileDispositionInfo,&drop,sizeof(drop)))
        return STAGE_DISPOSITION;
    return STAGE_READY;
}
static int file_stage_rewind(FileStage *stage) {
    LARGE_INTEGER zero={0};
    return FlushFileBuffers(stage->file)&&SetFilePointerEx(stage->file,zero,NULL,FILE_BEGIN);
}
static int file_stage_discard(FileStage *stage) {
    HANDLE file=stage->file;
    if(!file) return 1;
    stage->file=NULL;
    FILE_DISPOSITION_INFO drop={TRUE};
    int armed=SetFileInformationByHandle(file,FileDispositionInfo,&drop,sizeof(drop));
    return CloseHandle(file)&&armed;
}
typedef enum { STAGE_SAVED, STAGE_NOT_SAVED, STAGE_CLOSE_FAILED } StageResult;
static StageResult file_stage_commit(FileStage *stage,unsigned *error) {
    HANDLE file=stage->file;
    FILE_DISPOSITION_INFO keep={FALSE};
    if(!SetFileInformationByHandle(file,FileDispositionInfo,&keep,sizeof(keep))||
       !SetFileInformationByHandle(file,FileRenameInfo,stage->name,stage->size)) {
        *error=GetLastError();
        return STAGE_NOT_SAVED;
    }
    stage->file=NULL;
    return CloseHandle(file)?STAGE_SAVED:STAGE_CLOSE_FAILED;
}

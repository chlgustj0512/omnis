/* A zero FileHandle denotes an empty slot. Adapters with a valid zero
   descriptor must encode it. A grant is owned from open through validation.
   The table owns readers separately, even if the host shares a file cursor.
   No VM allocation, callbacks into tasks or ambient command table here. */
typedef struct FileTable {
    FileHandle grants[MAX_FILE_GRANTS];
    struct { FileHandle handle; unsigned serial; int generation,grant; } leases[TASK_SLOTS];
    int generation;
    unsigned first_close_error;
} FileTable;

/* A failed admission cannot issue a reader. A rejected open file still
   belongs to the table until the caller unwinds the set of inputs. */
typedef enum { GRANT_READY, GRANT_BAD_SLOT, GRANT_OPEN_FAILED, GRANT_NOT_FILE } GrantStatus;
static GrantStatus file_try_grant(FileTable *table,int index,const FilePath *path,FileAccess access,unsigned *error) {
    if(!table || index<0 || index>=MAX_FILE_GRANTS || table->grants[index]) return GRANT_BAD_SLOT;
    FileHandle handle=file_host_open(path,access,error);
    if(!handle) return GRANT_OPEN_FAILED;
    table->grants[index]=handle;
    return file_host_regular(handle)?GRANT_READY:GRANT_NOT_FILE;
}
static unsigned file_drop_grants(FileTable *table) {
    unsigned failure=0;
    for(int k=0;k<MAX_FILE_GRANTS;++k) if(table->grants[k]) {
        FileHandle handle=table->grants[k];
        table->grants[k]=0;
        unsigned error;
        if(!file_host_close(handle,&error)&&!failure) failure=error;
    }
    return failure;
}
static int file_close_lease(FileTable *table,unsigned slot,unsigned *error) {
    /* Revoke every alias before calling the host, including at fatal exit.
       On failure quarantine the slot. The numeric handle might have been
       reused, so neither the scheduler nor exit cleanup may retry it. */
    table->leases[slot].serial=0;
    if(!file_host_close(table->leases[slot].handle,error)) {
        if(!table->first_close_error) table->first_close_error=*error;
        return 0;
    }
    table->leases[slot].handle=0;
    return 1;
}
typedef struct { unsigned lease,grant; } FileRelease;
/* A fault can unwind past the scheduler. Revoke remaining readers before
   releasing the host grants. No allocation, no retry of a quarantined slot. */
static FileRelease file_release_all(FileTable *table) {
    FileRelease result={0};
    for(unsigned k=0;k<TASK_SLOTS;++k) if(table->leases[k].serial) {
        unsigned error;
        if(!file_close_lease(table,k,&error)&&!result.lease) result.lease=error;
    }
    result.grant=file_drop_grants(table);
    return result;
}

/* A stable input must fill the requested span. A short read is progress,
   not the end. A partial prefix on error or EOF is never published.
   Also called by the paced producer, which cannot enter the VM. */
static FileRead file_read_exact(FileHandle file,void *data,unsigned size) {
    unsigned char *bytes=data;
    unsigned used=0;
    while(used<size) {
        FileRead part=file_host_next(file,bytes+used,size-used);
        if(!part.count) return part;
        used+=part.count;
    }
    return (FileRead){.count=used};
}

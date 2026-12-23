#ifndef OMNIS_GENERATOR_VM_H
#define OMNIS_GENERATOR_VM_H
#include <stddef.h>
#ifdef OMNIS_PORTABLE
#define OM_GENERATOR
unsigned om_direct_rows(void);
#elif defined(OMNIS_GENERATOR_EXPORT)
#define OM_GENERATOR __declspec(dllexport)
#else
#define OM_GENERATOR __declspec(dllimport)
#endif

/* Callback arguments are borrowed only until the callback returns.
   word is present for expression commands, NULL for flow commands. */
typedef void (*OmCommandSink)(void *context,const char *op,const int *indices,int count,const char *word);
typedef void (*OmErrorSink)(void *context,const char *code,int line);
/* All buffers in a successful result belong to the caller. Indices and
   line numbers are relative to the first keyword, never to the file. */
enum OmWordKind { OM_WORD_END, OM_WORD_NAME, OM_WORD_NUMBER, OM_WORD_STRING,
                  OM_WORD_QUOTED, OM_WORD_PUNCT, OM_WORD_BITS };
typedef struct {
    int kind,begin,end,line,count;
    unsigned *points;
} OmWord;
typedef struct {
    char op[24];
    int first,after,mark,id;  /* id is -1 for unpinned references */
    int arity,child[2];
} OmTypePart;
typedef struct {
    OmTypePart *parts;  /* immutable postfix type, relative to this statement */
    int part_count;
    char key[16];
    int label,first,after;  /* zero-based, after is exclusive */
} OmField;
typedef struct {
    OmField *fields;
    int field_count,has_fields;
    OmField *annotations;
    int annotation_count;
    void *prepared; /* opaque host-owned expression commands, no VM values */
    OmWord *words,declared;
    int count,kind_end,bytes,last_line;
    char kind[24],error[32];
    int error_line,error_at;
} OmScan;
OM_GENERATOR int om_types_available(void);
OM_GENERATOR int om_annotations_available(void);
OM_GENERATOR int om_scan_planned(const char *text,int bytes,OmScan *out,void *(*allocate)(size_t),OmCommandSink prepare);
#ifdef OMNIS_SOURCE_COMPILER
/* A lexical read stops before field/type processing. -1 means VM exhaustion. */
OM_GENERATOR int om_read_words(const char *text,int bytes,OmScan *out,void *(*allocate)(size_t));
OM_GENERATOR const char *om_word_label(int kind);
#endif
OM_GENERATOR void om_generator_open(const char *path);
OM_GENERATOR int om_run_image(int argc,wchar_t **argv);
OM_GENERATOR void om_generate_statement(const char *text,size_t bytes,const char *form,const int *shape,int count,
                                        OmCommandSink emit,OmErrorSink fail,void *context);
OM_GENERATOR void om_generate_checked(const OmScan *scan,const char *form,const int *shape,int count,
                                      OmCommandSink emit,OmErrorSink fail,void *context);
#endif

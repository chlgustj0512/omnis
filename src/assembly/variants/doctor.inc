/* The historical driver calls om_startup before processing commands.
   Use that interface to layer commands over the original component check. */
#include "../doctor.inc"
#include "scalar.inc"
#ifdef OMNIS_REVISION
#include "revision.inc"
#endif
#ifdef OMNIS_COMPARE
#include "compare.inc"
#endif
#ifdef OMNIS_EXAMPLES
#include "examples.inc"
#endif
#ifdef OMNIS_ROLES
#include "roles.inc"
#endif
#ifdef OMNIS_DIAGNOSTICS
#include "diagnostic.inc"
#endif
#ifdef OMNIS_STREAM
#include "transform.inc"
#endif

static int variant_startup(int argc,wchar_t **argv) {
#ifndef OMNIS_REVISION
    /* The first scalar editor was dispatched before the component check. */
    int scalar=scalar_command(argc,argv);
    return scalar>=0 ? scalar : om_startup(argc,argv);
#else
    int status=om_startup(argc,argv);
#ifdef OMNIS_STREAM
    if(status<0) status=stream_command(argc,argv);
#endif
#ifdef OMNIS_DIAGNOSTICS
    if(status<0) status=diagnostic_command(argc,argv);
#endif
#ifdef OMNIS_ROLES
    if(status<0) status=roles_command(argc,argv);
#endif
#ifdef OMNIS_EXAMPLES
    if(status<0) status=examples_command(argc,argv);
#endif
#ifdef OMNIS_COMPARE
    if(status<0) status=compare_command(argc,argv);
#endif
    if(status<0) status=revision_command(argc,argv);
    return status>=0 ? status : scalar_command(argc,argv);
#endif
}
#define om_startup variant_startup
#define OMNIS_VARIANT_INSTALLED 1

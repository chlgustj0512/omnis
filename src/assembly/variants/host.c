/* Compile the archived driver unchanged. Only this translation unit
   enables visit recording. The private generator and checker never do. */
#ifdef OMNIS_DIAGNOSTICS
#include "diagnostic_state.h"
#endif
#if defined(OMNIS_TRACE) && !defined(OMNIS_ARCHIVED_TRACE)
#define OMNIS_VISIT_HOST 1
#endif
#ifdef OMNIS_ARCHIVED_HOST
#include "compiler.c"
#else
#include "../../targets/current/compiler.c"
#endif
#ifndef OMNIS_VARIANT_INSTALLED
#error "the archived host did not use the selected command adapter"
#endif

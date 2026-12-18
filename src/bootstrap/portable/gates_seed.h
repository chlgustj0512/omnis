/* Only the host uses the generated gate identities. The generator and
   checker compile the original circuit operations in their own units. */
#define OMNIS_GATE_RECIPES 1
#if defined(OMNIS_SOURCE_COMPILER) || defined(OMNIS_ARCHIVED_HOST)
#include "gates_front.inc"
#else
#if defined(OMNIS_ASSEMBLY_HOST) || defined(OMNIS_READBACK_HOST)
#define OMNIS_HOST_REPLAY 1
#endif
#include "../../seed/main.c"
#endif
#undef OMNIS_GATE_RECIPES
#include "wiring_host.inc"

/* Only the host uses the generated gate identities. The generator and
   checker compile the original circuit operations in their own units. */
#define OMNIS_GATE_RECIPES 1
#include "gates_front.inc"
#undef OMNIS_GATE_RECIPES
#include "wiring_host.inc"

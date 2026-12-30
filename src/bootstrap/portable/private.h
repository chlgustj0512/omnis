/* Retain the same allocator, arithmetic budget and failure context as a
   separate VM DLL. No memory or Number value crosses the C interface. */
#define OM_PREFIX2(p,n) p ## n
#define OM_PREFIX(p,n) OM_PREFIX2(p,n)
#define OM_PRIVATE(n) OM_PREFIX(OM_INSTANCE,n)
#define om_alloc OM_PRIVATE(om_alloc)
#define om_copy OM_PRIVATE(om_copy)
#define om_fail OM_PRIVATE(om_fail)
#define om_tick OM_PRIVATE(om_tick)
#define num_literal OM_PRIVATE(num_literal)
#define num_neg OM_PRIVATE(num_neg)
#define num_binary OM_PRIVATE(num_binary)
#define num_binary_in OM_PRIVATE(num_binary_in)
#define num_compare OM_PRIVATE(num_compare)
#define num_is_integer OM_PRIVATE(num_is_integer)
#define num_nonnegative_i64 OM_PRIVATE(num_nonnegative_i64)
#define num_bounded_unsigned OM_PRIVATE(num_bounded_unsigned)
#define num_decimal_text OM_PRIVATE(num_decimal_text)
#define num_text OM_PRIVATE(num_text)

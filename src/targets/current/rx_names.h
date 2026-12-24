#define RX_SPELL(name) [RX_##name]=#name,
static const char *const rx_label_name[RX_LABELS]={ RX_LABEL_LIST(RX_SPELL) };
#undef RX_SPELL
#undef RX_LABEL_LIST

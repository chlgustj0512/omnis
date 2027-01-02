/* Leave one real worker waiting at the start gate. No callback may run. */
static HANDLE probe_create_thread(LPTHREAD_START_ROUTINE start,void *context) {
    static unsigned calls;
    if(GetEnvironmentVariableA("OMNIS_TEST_PARTIAL_START",NULL,0)&&++calls==2) return NULL;
    return CreateThread(NULL,0,start,context,0,NULL);
}
#define CreateThread(a,b,f,c,d,e) probe_create_thread(f,c)

/* A canonical ONS snapshot has its own identity. Name the bytecode origin
   after that verified revision; never use an unchecked CLI value as a path.
   No external dependency set, alternative generator, source or backend. */
static int revision_command(int argc,wchar_t **argv) {
    const int create=argc>=2&&!wcscmp(argv[1],L"build-revision");
    const int check=argc>=2&&!wcscmp(argv[1],L"verify-revision");
    if(!create&&!check) {
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help"))) {
            puts("omnis build-revision 패키지.ons 기준판본 새파일.obc");
            puts("omnis verify-revision 패키지.ons 기준판본 대조할파일.obc");
        }
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8); atexit(cleanup);
    if(argc!=5||!*argv[2]||!*argv[3]||!*argv[4])
        om_fail("E_ARGUMENT","정규 패키지와 확인한 판본, 실행 파일 경로가 필요합니다.");
    const char *file=utf8(argv[2]),*expected=utf8(argv[3]),*destination=utf8(argv[4]);
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    int packed=0;
    char *source=standalone_source(file,&packed,NULL,0,NULL);
    tool_document_location(file);
    if(!packed||!package_id||!loaded_revision) om_fail("E_PACKAGE","판본이 있는 정규 패키지를 지정하세요.");
    if(!equal(expected,loaded_revision)) om_fail("E_REVISION","지정한 판본이 원본과 다릅니다.");
    const char *origin=join_text(loaded_revision,".ons","");
    /* verified_image resets the document before running the normal OBC reader.
       Keep all the source identities in the receipt before that transition. */
    Buffer receipt={0};
    append(&receipt,"{\"format\":\"omnis-build-revision/1\",\"packageId\":");json_string(&receipt,package_id);
    append(&receipt,",\"revision\":");json_string(&receipt,loaded_revision);
    append(&receipt,",\"origin\":");json_string(&receipt,origin);
    Buffer image=verified_image(source,origin);
    append(&receipt,",\"imageSha256\":");json_string(&receipt,revision_hash(image.data,image.length));
    write_flow_index(&receipt,"bytes",(int)image.length);
    append(&receipt,check?",\"action\":\"verified\"}":",\"action\":\"created\"}");
    tool_document_location(destination);
    if(check) {
        if(!same_stored_bytes(wide(destination),image.data,image.length,0))
            om_fail("E_IMAGE_MISMATCH","대조한 실행 파일이 지정한 판본을 다시 빌드한 결과와 다릅니다.");
    } else publish_bytes(destination,image.data,(DWORD)image.length,0,0);
    if(puts(receipt.data)==EOF||fflush(stdout)) om_fail("E_IO","판본 빌드 결과를 출력할 수 없습니다.");
    return 0;
}

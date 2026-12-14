"""Four new asymmetric path arrangements generated after freezing the transfer protocol."""
def make():
    data=[
        ("중형","소형","배차","운행수당","상세통계","산마루뜰","별마을언덕","배차확정",8960,False,
         [[2,6],[3,4,2]],[1,1],0,9230,"중형 배차에 붙는 고정 수당 중 8960원짜리 한 항목만 9230원으로 바꿔 줘."),
        ("야외","온실","재배","생산장려금","재배명세","박하사탕집","토마토햇살","입고확정",243,True,
         [[3,3],[6,2]],[1,1],1,278,"온실 재배로 받는 개당 장려금에서 한 항목만 243원에서 278원으로 올려 줘."),
        ("단면","양면","제본","제본합산액","수주보고","향나무수첩","노을풀밭","주문확인",573,True,
         [[3,2,4],[5,2,4,3]],[1,2],1,536,"양면 제본 한 권당 비용에서 573원짜리 항목 하나만 536원으로 낮춰 줘."),
        ("지상","지하","점검","방문기본액","방문대장","돌고래고개","구름꽃화분","완료동의",19600,False,
         [[6,3,3],[2,5]],[2,1],0,19300,"지상 점검의 기본 비용 중 한 항목을 19600원에서 19300원으로 내려 줘.")]
    projects,cases=[],[]
    for i,(a,b,topic,fn,audit,x,y,flag,old,rate,lengths,shared,side,new,q) in enumerate(data):
        stems=["등불소나기","들꽃찻잔","파랑지붕","달빛풀잎"]
        suffix=["산출","원가","처리","수합","연결","인계"]
        branches=[[[stems[j]+s for s in suffix[:n]] for j,n in enumerate(lib)] for lib in lengths]
        p=dict(uid=f"outside136/{i}",roles=[a+topic,b+topic],labels=[a,b],condition=flag,variant=615+i,
               names=[x,y],func=fn,audit=audit,old=old,rate=rate,shared=shared,branches=branches)
        projects.append(p)
        cases.append(dict(group="open",steps=[dict(request=q)],side=side,new=new,reason="layout",
                          allow=[j for j in range(len(lengths[side])) if j!=shared[side]]))
    return projects,cases

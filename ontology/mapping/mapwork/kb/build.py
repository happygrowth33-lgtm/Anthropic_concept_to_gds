"""Offline firmware contract and project status. No simulation or Git calls at build time."""
import collections
import json
import re
from .capture import HERE, BASE, rows, decoder, sha

LINK=dict(LINK_CTL=0x8000,LINK_STATUS=0x8004,LINK_DATA=0x8008,LINK_HIGH=0x800c,LINK_START=0x8010,
          LINK_EVENT=0x4000,LINK_LAST=0x4004,LINK_REFRESH=0x4008)
STRIDES=dict(TX='+ 4i · i 0–15', RX='+ 4i · i 0–15', TX_EXTRA='+ 4i · i 0–1', RX_EXTRA='+ 4i · i 0–1',
             PLACES='+ 4x + 0x40y · 타일 좌표',COUNTER='+ 4k · k 0–63',DMA_WINDOW='+ 4w · w 0–1')
BOX=dict(magic='BOX_MAGIC 0x31584F42를 확인한다.',version='프로그램이 설정한 버전이다.',
         autorun='기동 시 BOX_AUTO 0x4F545541이면 대기 중인 명령을 실행한다.',
         cmd='인자 기록 후 마지막에 쓴다. 0은 접수 또는 대기다. 완료는 done으로 확인한다.',
         arg='명령별 인자 4워드. cmd 전에 기록한다.',done='처리 완료 횟수다. 제출 전의 값과 비교한다.',
         state='제어기 상태 B_*',result='완료 후 E_*를 확인한다. 0이면 성공이다.',
         n_faults='누적 장애 수다. 최근 16건의 순환 로그와 함께 읽는다.')
DMA_TESTS=dict(reset='리셋 후 ID, 채널 수, 주소 범위와 기본 설정',full_word='부분 쓰기 무시와 전체 워드 쓰기',
               descriptor_and_refusal='채널별 명령 수락과 거절 비트 해제',done_pop='완료 한 건만 소비',
               error_peek_pop='페이지를 반복 조회한 뒤 코드 읽기로 오류 한 건 소비',window_w1c='창 종료 상태를 1 쓰기로 해제')
GROUPS={'geometry':'GEO_R1 GEO_R2 GEO_R3 GEO_R4 GEO_R5 ZONES ZONESZ MAXDLU',
        'admin_erase':'JOB JOBZ','heat':'TMON THCFG THPER THGAP TEMP TTTEMP',
        'irq':'IMASK ISTAT','soft_reset':'BUCR','retry':'RDCFG',
        'wear':'BLKCFG MAXPEC AVGPEC PECNOW SPARE BLOCKS','read_count':'RDLIM',
        'write_order':'WRCFG','admin_log':'LOGKIND NERR NLINK NSNAP NLOST',
        'scratchpad':'SMEMSA SMEMSZ','reduced':'REDCAP','admin_reg':'CTRL ADMID'}
GROUP={k:'need/'+key for key,names in GROUPS.items() for k in names.split()}
GROUP['LOCKOUT']='sys/S16'

def read(name):
    return json.loads((HERE/name).read_text())

def install(con,p,save_csv):
    s=read('snapshot.json')
    v=read('virtual.json')
    dma=read('dma.json')
    data=s['source']
    abi=s['abi']
    values=abi['constants']
    hashes=abi['hashes']
    assert BASE==s['commit']==dma['commit']
    assert dma['rtl_sha256']==data['sha256']['rtl/soc/dma_regs.sv']
    assert dma['bench_sha256']==sha((HERE/'tb_fw_dma.sv').read_bytes())
    assert hashes['ctl.bin']==v['program']
    con.executescript((HERE/'schema.sql').read_text())
    sql=con.execute
    def add(table,*args):
        sql('INSERT INTO '+table+' VALUES('+','.join('?'*len(args))+')',args)
    def anchor(path,pattern,start=1):
        for i,line in enumerate(data['headers'][path],1):
            if i>=start and re.search(pattern,line.split('//')[0]):
                return path+':'+str(i),line
        raise ValueError((path,pattern))
    def reg(name,space,addr,stride,size,access,reset,note,risk,src,decl,ip,line=None):
        addr_text=('0x%08X' if space not in ('HBF','AON','table','fault') else '+0x%03X')%addr
        add('fw_register',name,space,addr,addr_text,stride,size,access,reset if reset!='-' else None,
            note,risk,src,decl,ip,line or None)

    add('fw_build',BASE,abi['compiler'],' '.join(abi['arch']),hashes['ctl.bin'],hashes['rom.hex'],
        abi['lengths']['ctl.bin'],abi['lengths']['rom.bin'],values['box_t'],values['table_t'],values['fault_t'],
        dma['tool'],dma['bench_sha256'])
    for path,digest in {**data['sha256'],**s['digests']}.items():
        add('fw_source',path,digest)
    for k,val in values.items():
        add('fw_constant',k,val)
    for k,space,access,reset,code,desc,bits,ip in rows('registers.psv'):
        src=decoder(code)
        rtl=data['anchors'][src]
        stride=STRIDES.get(k,'')
        if k.startswith('PIN_'):
            stride='+ 0x10s · s < NSTK'
        if space=='AON':
            addr=int(re.search(r"12'h([0-9a-fA-F]{3})",rtl)[1],16)
            decl=None
        else:
            decl,_=anchor('sw/ctl/hal.h',r'\b'+('LINK' if space=='LINK' else k)+r'\b')
            if space=='LINK':
                addr=values['LINK']+LINK[k]
                stride='+ 0x10000c · c 0–31'+(' + 0x10k · k 0–3' if LINK[k]<0x8000 else '')
            elif space=='DMA':
                addr=values['DMA']+values[k]
            else:
                addr=values[k]
        risk={'POP':'읽기 시 소비','FIFO':'읽기 시 소비','RO/POP':'쓰기 시 소비','W1C':'1 쓰기로 해제',
              'RW/CLEAR':'쓰기 시 초기화'}.get(access)
        if 'W1C' in access:
            risk='1 쓰기로 해제'
        if k=='LINK_CTL':
            risk='링크 리셋 제어'
        if 'CMD' in access or k in ('SYS_RESTART','LINK_START','TX_TAKE'):
            risk='쓰기 시 실행'
        reg(k,space,addr,stride,4,access,reset,desc,risk,src,decl,ip)
        if bits!='-':
            for field in bits.split(','):
                rng,name=field.split()
                ends=rng.split(':')
                hi,lo=int(ends[0]),int(ends[-1])
                fa={'POP':'RO · POP','PEEK':'RO','FIFO':'RW · FIFO','RW/CMD':'RW'}.get(access,access)
                if k in ('SYS_RESTART','WD_STATE','PKT_ERR','DMA_REFUSED','DMA_LOST'):
                    fa='W1C'
                elif k in ('PIN_IN','UART_STATE','DMA_STATE'):
                    fa='W1C' if lo>={'PIN_IN':16,'UART_STATE':8,'DMA_STATE':3}[k] else 'RO'
                    if k=='PIN_IN' and lo==18:
                        fa='bit18로 갱신'
                if k=='LINK_CTL' and name=='adapter_on':
                    fa='RO'
                if k=='UART_DATA' and name=='valid':
                    fa='RO'
                fv=None
                if re.fullmatch('(?:0[xX][0-9a-fA-F]+|[0-9]+)',reset):
                    fv=hex((int(reset,0)>>lo)&((1<<(hi-lo+1))-1))
                add('fw_field',k,name,hi,lo,fa,fv,'',None)
    for r in s['regs']:
        k=r['name']
        src,rtl=anchor('rtl/hbf/hbf_csr_pkg.sv',r'\bA_'+k+r'(?:_0)?\s*=')
        assert int(re.search(r"12'h([0-9a-fA-F]{3})",rtl)[1],16)==r['offset']
        access=sorted({f['access'] for f in r['fields']})
        special={'W0C':'0 쓰기로 해제','W1C':'1 쓰기로 해제','W1S':'1 쓰기로 설정'}
        risk=' · '.join(special[x] for x in access if x in special)
        note='채널별 사이드밴드 MMIO. 필드별 쓰기 속성을 확인한다.'
        if r['bytes']>4:
            note+=' 전체 폭은 여러 워드다. flash_reg는 32비트만 전송한다.'
        reg(k,'HBF',r['offset'],'',r['bytes'],'/'.join(access),None,note,risk,src,None,
            GROUP.get(k,'need/mmio'),r['line'])
        for f in r['fields']:
            add('fw_field',k,f['name'],f['high'],f['low'],f['access'],
                None if f['reset'] is None else hex(f['reset']),f['meaning'],f['line'] or None)
    base=int(re.search(r'0x[0-9A-Fa-f]+',data['anchors']['sw/ctl/ctl.ld:4'])[0],16)
    for space,name,dtype in abi['fields']:
        k=space+'.'+name
        path='sw/ctl/'+('ctl' if space=='table' else 'box')+'.h'
        src,l=anchor(path,r'^\s*'+dtype+r'\s+.*\b'+name+r'\b',dict(box=22,table=8,fault=16)[space])
        size=values[k+'.size']
        unit=4 if dtype=='u32' else values['fault_t']
        assert size%unit==0 and values[k]+size<=values[space+'_t']
        note=l.partition('//')[2].strip()
        if space=='box':
            note=BOX.get(name,note)
        offset=values[k]
        addr=base+offset if space=='box' else offset
        ip='npu/R3' if space=='table' else ('npu/R19' if name in ('lost','lost_page','doubts') else 'npu/R16')
        stride=('box + 0x%03X'%offset if space=='box' else space+'_t 기준')
        if size>unit:
            stride+=' · '+str(size//unit)+' × '+str(unit)+' B'
        reg(k,space,addr,stride,size,dtype,None,note or k,None,src,None,ip)
    for result in v['tests']:
        add('fw_test',result['test'],'virtual',result['seed'],int(result['good']),result['text'],
            'tb/soc/ctl/fw_virt.py',v['program'])
    for name in dma['checks']:
        add('fw_test','rtl.'+name,'dma_regs',None,1,DMA_TESTS[name],
            'ontology/mapping/mapwork/kb/tb_fw_dma.sv',dma['rtl_sha256'])
    for key,title,summary,ips,regs,tests,sources in rows('topics.psv'):
        add('fw_guide',key,title,summary,sources)
        for t,refs in [('fw_requirement',ips),('fw_reference',regs),('fw_evidence',tests)]:
            if refs!='-':
                for ref in refs.split():
                    add(t,key,ref)
    seq=collections.Counter()
    for key,title,desc,src in rows('steps.psv'):
        seq[key]+=1
        add('fw_step',key,seq[key],title,desc,src)
    for k,title,detail,source,topic in rows('codes.psv'):
        add('fw_api',k,k.split('_')[0],title,detail,'sw/ctl/'+source,topic)
    for op,status,meaning,ip in rows('response.psv'):
        add('fw_response',op,int(status),meaning,ip)
    for path,doc in s['package'].items():
        assert doc['firmware_sha256']==hashes
        for r in doc['runs']:
            add('soc_package_run',path.split('soc_')[1].split('.')[0],r['model'],r['seed'],r.get('phy','model'),
                int(r['passed']),doc['stacks'],doc['channels_per_stack'],r['pages_read'],r['beats_checked'],
                r['values_checked'],hashes['ctl.bin'],r['log_sha256'],path)
    con.commit()
    assert not sql('pragma foreign_key_check').fetchall()
    def query(table):
        return [dict(r) for r in sql('select * from '+table)]
    p['kb']=dict(index=query('soc_knowledge'),build=query('fw_build')[0],regs=query('fw_register'),fields=query('fw_field'),
                 guides=query('fw_guide'),steps=query('fw_step'),api=query('fw_api_values'),
                 tests=query('fw_test'),links=query('fw_requirement'),refs=query('fw_reference'),
                 evidence=query('fw_evidence'),responses=query('fw_response'),runs=query('soc_package_run'),
                 progress=query('soc_progress'),layout=query('sdd_layout'),
                 blocked=query("sdd_path WHERE role='primary' AND verification_state='blocked'"),
                 constants=[{'symbol':k,'value':v} for k,v in values.items() if k.startswith(('K_','IRQ_','F_'))
                            or k in ('NCH','BOX_MAGIC','BOX_AUTO','TABLE_MAGIC','IMAGE_MAGIC','WD_KEY','DMA_WRITE','DMA_LIST','DMA_IN_WINDOW')])
    interface={k:p['kb'][k] for k in ('build','regs','fields','api','responses','constants')}
    interface['source_sha256']={x['path']:x['sha256'] for x in query('fw_source')}
    interface_text=json.dumps(interface,ensure_ascii=False,indent=2)+'\n'
    exports={'fw-registers':'fw_register_status','fw-fields':'fw_field','fw-api':'fw_api_values',
             'fw-responses':'fw_response','fw-steps':'fw_step','fw-trace':'fw_trace','fw-tests':'fw_test',
             'soc-progress':'soc_progress','soc-package':'soc_package_run'}
    for file,table in exports.items():
        cursor=sql('SELECT * FROM '+table)
        save_csv(file+'.csv',[x[0] for x in cursor.description],cursor)
    return interface_text

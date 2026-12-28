"""Suggest trace links for review, not inferred test coverage."""
from pathlib import Path
from collections import Counter,defaultdict
import re
def hbf(r):
    sec=r['section'];s=r['text']
    mapping='''4.2 rate
4.3 channels
4.5.3 test_ports
4.6 geometry
5.1.2 grades
5.1 ucie
5.2.4.1 admin_feature
5.2.4.2 admin_feature
5.2.4.3 admin_erase
5.2.4.4 admin_log
5.2.4.5 admin_bist
5.2.4.6 zones
5.2.4.7 reduced
5.2.4.8 admin_reg
5.2.4.9 admin_reg
5.2.4.10 grades
5.2.4 types
5.2 ucie
5.3.3 scratchpad
5.3.2 batch
5.3 read_sizes
5.4.3 raw
5.4.2 scratchpad
5.4 write_sizes
5.5 read_status
5.7 geometry
5.8 sideband
5.9.1 always_on
5.9.2.5 soft_reset
5.9.2 mmio
6 ucie
7.3 resets
7.4 power_up
7.5 power_up
7.6 stop
8.8 firmware
8.9 admin_bist
8 test_ports
9.2 heat
10 outline
11.3 scratchpad
11.4 wear
11.5.1.6 retry
11.5.1.8 reduced
11.5.1 read_status
11.5.2.4 pending
11.5.2.5 collect
11.5.2.6 write_order
11.5.2.7 program_fail
11.5.2.8 bad_blocks
12 security'''
    for q in mapping.splitlines():
        prefix,parent=q.split()
        if sec==prefix or sec.startswith(prefix+'.'):return 'need/'+parent
    if sec.startswith('4.') or sec in ('4','11','9','5.6'):
        for pat,n in [('ECC|bit error','ecc'),('channel|clock','channels'),('bump|lane|phy','phy'),('spare|bad block','bad_blocks'),('read count','read_count'),('scratchpad','scratchpad'),('UCIe','ucie'),('TSV|through.silicon','tsv'),('power.up','power_up'),('program fail','program_fail'),('write order','write_order'),('erase','admin_erase')]:
            if re.search(pat,s,re.I):return 'need/'+n
    return ''
def suggest(r):
    if r['parent']:return r['parent']
    name=Path(r['source']).stem;sec=r['section'];s=r['text']
    if r['page']:return hbf(r)
    if name=='soc':
        n=re.search(r'^([0-9]+)',sec)
        z={'5':'13','6':'9','7':'7','8':'23','9':'5','10':'6','11':'4','12':'12','13':'16','14':'3','15':'17','16':'18'}
        return 'npu/R'+z[n[1]] if n and n[1] in z else ''
    if r['domain']=='UCIe':
        if re.search(r'\b(sideband|sbreg|sb)\b',s,re.I):return 'need/sideband'
        if re.search(r'\bphy\b|lane repair|skew|clock recovery',s,re.I):return 'need/phy'
        return 'need/ucie'
    named={'attn':'npu/R5','vec':'npu/R6','engine':'npu/R4','hbm':'npu/R2','step_model':'npu/R8','ecc':'need/ecc','hbf_top':'need/channels','hbf_join':'need/ucie'}
    if name in named:return named[name]
    if r['domain']=='HBF':
        for pat,n in [('ECC|BCH','ecc'),('read retry|read level','retry'),('TSV','tsv'),('telemetry|log page','admin_log'),('temperature|throttl','heat'),('BIST','admin_bist'),('wear','wear'),('retired','reduced'),('secure erase','admin_erase'),('sideband','sideband'),('reset','resets'),('host channel|channel clock','channels'),('batch','batch'),('program fail','program_fail'),('read count','read_count'),('UCIe','ucie'),('IRQ|interrupt','irq'),('status','read_status'),('MMIO|register','mmio')]:
            if re.search(pat,s,re.I):return 'need/'+n
    return ''
def method(r):
    s=r['text'];p=r['parent'];sec=r['section']
    if r['mode']=='unconfirmed':return '표준 원문과 비트 단위 대조'
    if r['page'] and sec.startswith(('7.1','7.2','9.3','9.4','10.')):return '물리 규격·전기 한계 대조'
    if r['page'] and sec.startswith('8.'):return 'DFT·디버그 시퀀스 검증'
    if p in ['need/ucie','need/sideband','need/phy']:return '프로토콜 대조와 상호운용 시험'
    if p in ['npu/R18','npu/R20','need/outline']:return '합성·배치·STA 보고서 대조'
    if p in ['npu/R19','need/ecc','need/read_status','need/retry','need/power_up','need/soft_reset']:return '장애 주입과 복구 결과 대조'
    if p in ['npu/R23','need/raw','need/read_order','need/write_order']:return '순서 속성 검증과 참조 모델 비교'
    if p in ['npu/R1','npu/R2','npu/R7','npu/R8','npu/R9','npu/R10','npu/R11','npu/R12','npu/R13','npu/R14','npu/R15','npu/R16','npu/R21','need/rate']:return '형상별 계수기와 임계값 대조'
    if p in ['need/mmio','need/always_on','need/admin_reg'] or re.search(r'\b(RW|RO|W1C)\b',s):return '초깃값·접근 권한·부작용 시험'
    if r['mode'] in ['parameter','table','matrix']:return '값과 허용 범위 대조'
    return '조건과 기대 결과 정의 후 시험'
def enhance(d,p):
    for r in d['rows']:
        if r['flag']!='candidate':r.update(method='',mapping='');continue
        parent=suggest(r)
        if parent: assert parent in p['cards'],parent
        r['parent']=parent
        r['mapping']='source split' if r['mode']=='decomposed' else 'proposed' if parent else 'unassigned'
        r['method']=method(r)
    # All 326 previously reviewed HBF statements remain first-class separate records.
    d['stats']={b:dict(Counter(r['domain'] for r in d['rows'] if r['flag']==b)) for b in ['candidate','exclude','duplicate','change','verification']}
    return d

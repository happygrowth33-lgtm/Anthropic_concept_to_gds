"""Compare initial passes, without assigning the difference to any one ECO change."""
from pathlib import Path
import sys, re, csv, json, hashlib, subprocess
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]))
from route_rounds import start, collect
def first(log):
    text=log.read_text(errors='replace')
    steps=list(start.finditer(text))
    assert len(steps)>1
    data,snippet=collect(text[steps[0].start():steps[1].start()])
    assert len(data)==1 and collect(snippet)[0]==data
    return data[0],snippet
def census(home,name):
    log=(home/f'act-{name}.log').read_text()
    assert 'finished 0 peak' in log
    parts=re.findall(r'^CENSUS (.+)$',log,re.M)
    assert len(parts)==1
    values=parts[0].split()
    assert len(values)%2==0
    return dict(zip(values[::2],map(int,values[1::2])))
def check(file):
    subprocess.run(['sha256sum','-c','--quiet',str(file)],check=True)
def audit(ref,eco,home,output):
    bare=home/'act-bare'
    for f in [bare/'inputs.sha',bare/'verified.ok',home/'act-source.sha',home/'act-eco.sha']:check(f)
    before=census(home,'source')
    after=census(home,'eco')
    assert before['buffers']==0 and after['buffers']==3107
    assert before['retained.nets']+3107==after['retained.nets']+after['edited.nets']==50587
    assert after['other_unwired.nets']==before['other_unwired.nets']==19
    assert before['retained.vias']==605519
    assert after['retained.guided_nets']==44382 and after['edited.guided_nets']==6205
    assert after['retained.guides']+after['edited.guides']==587834
    for mode,n in [('prepare',44382),('reopen',0)]:
        log=(bare/(mode+'.log')).read_text()
        assert f'ACT_WIRES_REMOVED {n}\n' in log and 'PHYSICAL 50608 50587 587834 19 2 254855\n' in log
        assert 'finished 0 peak' in log
    inputs={k:v for v,k in (line.split('  ') for line in (bare/'reopened.sha').read_text().splitlines())}
    assert set(inputs)=={'prepare.v','prepare.guide','clean.odb'}
    folder=here/'rounds'
    folder.mkdir(exist_ok=True)
    data={}
    for name,source in [('source',ref),('eco',eco)]:
        row,raw=first(source)
        data[name]=row
        (folder/f'{name}.log').write_text(raw)
    a,b=data.values()
    assert a['completed']==18134 and b['completed']==189544
    assert a['vias']==687249 and b['vias']==1061833
    cols=list(a['layer'])
    assert cols==list(b['layer'])
    diff=lambda d:d['matrix']['Short']['M3']+d['matrix']['Short']['M5']
    record=dict(pass_number=1,scope='Only the first completed pass for each design. Clean input has not been routed.',
                counts={'source':before,'eco':after},measurements=data,
                short_m3_m5=[diff(a),diff(b)],clean_input=inputs,removed_wires=44382,
                power_shapes=254855,guide_count=587834)
    (folder/'comparison.json').write_text(json.dumps(record,indent=2)+'\n')
    for m in ('retained.tcl','strip.tcl'):
        assert (here/m).exists()
    with output.open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['설계','완료 회차','재검사 후 위반','100% 표시 시점','전체 비아','배선 길이 (µm)','단락 합계','M3·M5 단락','경과 시간 (초)'])
        for name,d in [('기존 배선',a),('버퍼 3,107개 추가',b)]:
            w.writerow([name,1,d['completed'],d['at_100_percent'],d['vias'],d['wire_um'],d['rule']['Short'],diff(d),d['wall_seconds']])
        w.writerow([])
        w.writerow(['레이어','기존 위반','수정안 위반','증감','기존 단락','수정안 단락'])
        for layer in cols:
            w.writerow([layer,a['layer'][layer],b['layer'][layer],b['layer'][layer]-a['layer'][layer],
                        a['matrix']['Short'][layer],b['matrix']['Short'][layer]])
        w.writerow([])
        w.writerow(['규칙','기존 위반','수정안 위반','증감'])
        for k in sorted(set(a['rule'])|set(b['rule'])):
            x,y=a['rule'].get(k,0),b['rule'].get(k,0)
            w.writerow([k,x,y,y-x])
        w.writerow([])
        w.writerow(['기존 설계의 최종 상세 배선 위반은 0건. 위 수치는 두 설계 모두 첫 회차 결과.'])
        w.writerow(['수정안의 기존 배선 44,382개를 제거한 비교용 입력은 가이드와 연결 검증까지 완료. 상세 배선 결과는 아직 없음.'])
    print('DRT_CHECK',record['short_m3_m5'],a['rule']['Short'],b['rule']['Short'],a['layer']['M3'],b['layer']['M3'])
if __name__=='__main__':audit(*map(Path,sys.argv[1:]))

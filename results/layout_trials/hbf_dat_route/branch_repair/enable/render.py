"""Make an offline comparison of the qualified trials, including all enable destinations."""
from pathlib import Path
import csv
import json
import re
import shutil
import sys
from review import sha,load,CORNERS

HERE=Path(__file__).resolve().parent


def render(ex,out,summary):
    snapshot=load(summary/'summary.json')
    old=(out/'HBF-DAT-SRAM-KO.html').read_text()
    original=old.split('const db=',1)[1].split(';\nconst el=',1)[0]
    data=json.loads(original)
    drive=data['stages']['drive']
    new=dict(label='읽기 활성화·주소 추가 조정',pins={},timing={})
    enables={}
    for c in CORNERS:
        item=snapshot['estimates'][c]
        older=drive['timing'][c]
        assert older['modified']==item['baseline']
        with (ex/'driver/check'/c/'endpoints.csv').open() as fp:rows=list(csv.DictReader(fp))
        pins=[]
        fanout=[]
        for row in rows:
            k,pin,s,t=row.values()
            if k=='enable':
                fanout.append([pin,float(s),float(t)])
            else:
                assert k=='address'
                bank,col,bit=map(int,re.findall(r'\[(\d+)\]',pin))
                pins.append([bit,bank,col,float(s),float(t)])
        pins.sort()
        assert len(fanout)==9 and len(pins)==88
        assert [v[:3] for v in pins]==[v[:3] for v in drive['pins'][c]]
        enables[c]=fanout
        new['pins'][c]=pins
        new['timing'][c]=dict(baseline=older['baseline'],modified=item['modified'],
            target=pins[15][3],before_target=older['before_target'],setup_endpoints=item['address']['setup']['failed'],
            hold_endpoints=item['address']['hold']['failed'],bus_setup_ps=item['address']['setup']['worst'],
            bus_hold_ps=item['address']['hold']['worst'])
    plan=load(ex/'resources.json')
    data['stages']['enable']=new
    data.update(enables=enables,chains=plan['chains'],before=plan['old_edges'],after=plan['new_edges'])
    page=old.replace(original,json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/'))
    extra='''<section><h2>최종 시험본의 읽기 활성화 신호</h2><p id="mode" class="note"></p>
<div class="scroll"><table><thead><tr><th>도착 핀</th><th>셋업 여유 (ps)</th><th>홀드 여유 (ps)</th></tr></thead><tbody id="enable"></tbody></table></div></section>
'''
    page=page.replace('<section><h2>주소선에서 바뀐 배선</h2>',extra+'<section><h2>최종 시험본의 배선 변경 구간</h2>')
    page=page.replace(" const item=db.stages[stage]",''' el('mode').textContent=corner+' 조건 · 세 번째 시험본에서 SRAM 8개와 유효 신호 레지스터 1개를 측정했습니다. 이 표는 상단의 공정 조건 선택에 따라 바뀝니다.';
 el('enable').innerHTML=db.enables[corner].map(([pin,s,t])=>'<tr><td>'+pin+'</td><td class="'+cls(s)+'">'+fmt(s,3)+'</td><td class="'+cls(t)+'">'+fmt(t,3)+'</td></tr>').join('');
 const item=db.stages[stage]''')
    page=page.replace("r.bit==='1b'?'1번 분기':r.bit","r.bit==='1b'?'1번 분기':r.bit==='3b'?'3번 분기':r.bit==='re'?'읽기 활성화':r.bit")
    page=page.replace('수정한 12개 구간에서 버퍼 82개를 제거했습니다.', '수정한 14개 구간에서 버퍼 93개를 제거하고 셀 17개의 구동력을 조정했습니다.')
    page=page.replace('두 번째 변경은 첫 번째 변경을 포함합니다.', '각 단계는 앞선 변경을 포함합니다. 세 번째 단계에서 읽기 활성화 버퍼 9개와 주소 3번 분기의 버퍼 2개를 추가 제거했습니다.')
    page=page.replace('두 번째 시험에서는 배선 가이드를 그대로 유지했습니다.', '비아와 길이 합계는 14개 구간의 배선을 합치기 전후를 비교한 값입니다.')
    page=page.replace('SRAM 주소선 88개의 타이밍','SRAM 주소와 읽기 활성화 타이밍')
    (out/'HBF-DAT-93-KO.html').write_text(page)
    for part in ['HBF-DAT-93-KO.csv','HBF-DAT-93-pins-KO.csv']:shutil.copyfile(summary/part,out/part)
    files=['resources.json','choices.json','initial.json','nets.txt','preflight/run.log','export/terminals.tsv',
           'export/original.tsv','export/run.log','physical/plan.json','physical/chains.tsv','physical/trial.tsv',
           'physical/original.tsv','physical/run.log','physical/before.log','driver/resources.json','driver/changes.tsv',
           'driver/apply/run.log','driver/apply/change.log']
    for c in CORNERS:
        for f in ['probe.log','check.tcl',c+'.json','endpoints.csv','result.json']:
            files.append(f'driver/check/{c}/{f}')
    for root in ['sat','driver/sat']:
        files.extend(str(p.relative_to(ex)) for p in (ex/root).iterdir() if p.is_file())
    for r in files:
        p=summary/r
        p.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(ex/r,p)
        assert sha(ex/r)==sha(p)
    print('READ_ENABLE_RECORDED',len(files),[new['timing'][c]['bus_setup_ps'] for c in CORNERS])


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    render(*map(Path,sys.argv[1:]))

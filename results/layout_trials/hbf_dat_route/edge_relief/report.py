"""Create the comparison CSV. Leave pending candidate measurements empty."""
import csv
import json
import sys
from pathlib import Path

R=Path(__file__).resolve().parent/'measured'


def build(dst):
    data=json.loads((R/'resources.json').read_text())
    curves=json.loads((R/'timing.json').read_text())
    paths=list(csv.DictReader((R/'routes.csv').open()))
    archive=json.loads((R/'progress.json').read_text())
    lines=[]
    def add(group,name,key,unit,old,new,note):
        lines.append((group,name,key,unit,old,new,note))
    assert len(paths)==data['saved']['changed_nets']==69
    for k,term,unit in [('length_nm','가이드 중심선 길이','µm'),('via_steps','층간 이동','회'),
                        ('M6_window_edges','SRAM 경계 M6 수평 구간','개'),('window_via_steps','경계의 층간 이동','회'),
                        ('terminal_access','핀 접근 기록','개')]:
        vals=[data[group][k] for group in ['before','after']]
        if k=='length_nm':vals=[f'{v/1000:.3f}' for v in vals]
        add('변경한 69개 신호','전체',term,unit,*vals,'전역 배선 추정치. 실제 상세 배선량은 추출 후 확인')
    for item in [dict(layer='합계',**data['total']),*data['per_layer']]:
        for field,name,unit in [('overfull','용량 초과 격자 구간','개'),('excess','초과 수요','트랙')]:
            add('방향별 자원 추정',item['layer'],name,unit,int(item[field+'_before']),int(item[field+'_after']),
                '원래 OpenDB 예약량에 가이드 차이를 반영. 상세 배선 DRC와 별도 집계')
    for corner in ('TT','SS','FF'):
        if corner not in curves:
            add('타이밍',corner,'검증 상태','','','','수정안 계산 대기')
            continue
        for key,term,unit in [('slew_violations','전이 시간 위반 핀','개'),('worst_slew_ps','최대 전이 시간','ps'),
                    ('slew_margin_ps','최소 전이 시간 여유','ps'),('common_setup_ps','공통 셋업 여유','ps'),
                    ('own_setup_ps','자체 셋업 여유','ps'),('hold_ps','홀드 여유','ps'),
                    ('cap_violations','부하 용량 위반','개'),('fanout_violations','팬아웃 위반','개')]:
            values=[curves[corner][variant][key] for variant in ('baseline','modified')]
            if unit=='개':values=list(map(int,values))
            add('타이밍',corner,term,unit,*values,'1 GHz 전역 배선 RC 추정. 공통 입출력 200 ps, 전이 시간 상한 320 ps')
    for item in archive['registered_passes']:
        add('원본 상세 배선',f"{item['pass_number']}회차",'완료 시 위반','건',item['count'],'',
            f"원본의 단락 {item['rules'].get('Short',0)}건 포함. 수정안 상세 배선 결과는 미확정")
    for p in paths:
        group='전이 시간' if p['group']=='slew' else '배선 위반'
        for key,metric,unit in [('guide_length_nm','가이드 중심선 길이','µm'),('via_steps','층간 이동','회')]:
            vals=[p[key+'_'+s] for s in ('before','after')]
            if unit=='µm':vals=[f'{float(v)/1000:.3f}' for v in vals]
            add(group,p['net'].replace(chr(92),''),metric,unit,*vals,'가이드 모델. '+p['terminals']+'개 연결점 유지')
    with dst.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['분류','대상','측정 항목','단위','기존','수정','검증 범위'])
        writer.writerows(lines)
    print('CSV',len(lines),dst.name)


if __name__=='__main__':
    build(Path(sys.argv[1]))

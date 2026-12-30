"""Inspect the 73 signal guides and compare the two separately measured options."""
import csv
import json
from pathlib import Path
import sys
import html
from collections import Counter
from plan import route
from viewer import segments

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/'edge_relief'
HISTORY=HERE.parent/'measured/edge_history'


def read(path):return json.loads(path.read_text())


def page(folder,output):
    m=read(folder/'resources.json')
    plan=read(folder/'plan.json')
    timing=read(folder/'timing.json')
    prev=read(HISTORY/'timing.json')
    info=read(HISTORY/'progress.json')
    main=read(folder/'setup.json')
    assert 'SS' in timing
    for k,v in timing.items():
        assert v['baseline']==prev[k]['baseline']
    before,after=(route.read_rows(folder/'physical'/name) for name in ('original.tsv','trial.tsv'))
    assert len(before)==len(after)==73 and before.keys()==after.keys()
    labels=list(csv.DictReader((BASE/'measured/routes.csv').open()))
    nets=[]
    for item in labels:
        k=item['net']
        nets.append(dict(key=k,group=item['group'],lines=[segments(before[k]),segments(after[k])],
                         nm=[float(item['guide_length_nm_'+s]) for s in ['before','after']],
                         vias=[int(item['via_steps_'+s]) for s in ['before','after']]))
    for k,t,l,v,_,_,r,w,_,_ in plan['extra']:
        nets.append(dict(key=k,group='ss',lines=[segments(before[k]),segments(after[k])],nm=[l,r],vias=[v,w]))
    assert Counter(n['group'] for n in nets)=={'marker':23,'slew':46,'ss':4}
    for i,k in enumerate(['before','after']):
        assert sum(n['nm'][i] for n in nets)==m[k]['length_nm']
        assert sum(n['vias'][i] for n in nets)==m[k]['via_steps']
    nets.sort(key=lambda n:(n['group']!='ss',n['nm'][1]-n['nm'][0]))
    macros=[]
    for line in (BASE.parent/'measured/verify.log').read_text().splitlines():
        if line.startswith('MACRO '):
            _,model,name,a,b,c,d,orient=line.split()
            macros.append([name.replace(chr(92),''),*[int(x)/1000 for x in (a,b,c,d)]])
    snaps={str(x['pass_number']):[] for x in info['locations']}
    incident=Counter()
    for row in csv.DictReader((HISTORY/'locations.csv').open()):
        keys=[s[4:] for s in row['sources'].split() if s.startswith('net:')]
        if after.keys()&set(keys):incident[int(row['pass'])]+=1
        if row['rule']=='Short':
            bounds=[int(row[n])/1000 for n in ('x1_nm','y1_nm','x2_nm','y2_nm')]
            snaps[row['pass']].append([*bounds,keys,row['layer']])
    for record in info['locations']:
        assert len(snaps[str(record['pass_number'])])==record['shorts']
        record['with_changed_signal']=incident[record['pass_number']]
    assert len(macros)==11 and len(snaps['26'])==14
    values=dict(nets=nets,macros=macros,snapshots=snaps,timing=timing,
                history=info['locations'],last=info['registered_passes'][-1])
    s=(BASE/'compare.html').read_text()
    s=s.replace(r'</label>\n<label','</label>\n<label').replace('69개','73개')
    s=s.replace('SRAM 주변 배선 가이드 비교','HBF_DAT · 73개 신호망의 전역 배선')
    s=s.replace('기존 배치를 유지하고 73개 신호선의 경로를 바꿨습니다.',
                '첫 시험의 69개 경로를 유지하고 저속 코너에서 위반이 남은 4개 경로를 추가로 바꿨습니다. 핀 156개의 접근 위치는 같습니다.')
    s=s.replace("option(select,'slew','전이 시간 관련 46개');",
                "option(select,'ss','저속 코너 추가 수정 4개');\noption(select,'slew','일반 코너 전이 시간 관련 46개');")
    s=s.replace("select.value='all';region.value","select.value='ss';region.value")
    lines=['<section class="box" style="margin:16px 0"><h2>신호 전환 시간 위반 수</h2><div class="scroll"><table><thead><tr><th>코너</th><th>원본</th><th>69개 수정</th><th>73개 수정</th><th>73개 수정 후 여유</th></tr></thead><tbody>']
    for corner in ('TT','SS','FF'):
        old=prev[corner]
        new=timing.get(corner,{}).get('modified')
        val='측정 대기' if new is None else str(int(new['slew_violations']))
        margin='—' if new is None else f"{new['slew_margin_ps']:+.1f} ps"
        cells=[corner,int(old['baseline']['slew_violations']),int(old['modified']['slew_violations']),val,margin]
        lines.append('<tr>'+''.join(f'<td>{x}</td>' for x in cells)+'</tr>')
    lines+=['</tbody></table></div><p class="small">최대 전환 시간 기준은 320 ps입니다. 여유는 해당 코너에서 가장 느린 핀을 기준으로 계산했습니다.</p></section>',
            '<section class="box"><h2>저속 코너의 SRAM 주소 경로</h2>',
            '<p class="small">출발 핀은 '+html.escape(main['source'])+'/QN이고 도착 핀은 '+html.escape(main['target'])+'/raddr[1]입니다.</p>',
            f"<p>데이터 도착 {main['arrival_ps']:,.1f} ps　·　요구 시각 {main['required_ps']:,.1f} ps　·　셋업 여유 {main['slack_ps']:+.1f} ps</p>",
            f"<details><summary>이 경로의 23개 핀과 구간별 지연 보기</summary><p class='small'>홀드 보정 버퍼 {main['hold_buffers']}개 구간의 지연은 배선을 포함해 {main['hold_rows_ps']:.1f} ps입니다. 버퍼를 조정하면 부하와 홀드 여유가 함께 달라집니다.</p>",
            '<div class="scroll"><table><thead><tr><th>핀</th><th>전환 (ps)</th><th>구간 지연 (ps)</th><th>도착 (ps)</th></tr></thead><tbody>']
    for row in main['ordered_path']:
        lines.append('<tr>'+''.join('<td>'+html.escape(str(row[name]))+'</td>' for name in ['pin','slew_ps','increment_ps','arrival_ps'])+'</tr>')
    lines.append('</tbody></table></div></details></section>')
    s=s.replace('<footer>',''.join(lines)+'<footer>')
    assert s.count('/*DATA*/')==1 and "select.value='ss'" in s
    s=s.replace('/*DATA*/',json.dumps(values,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    output.write_text(s)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    page(*map(Path,sys.argv[1:]))

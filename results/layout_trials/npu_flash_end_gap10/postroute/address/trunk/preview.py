"""Offline view of the new M2 links, extracted timing and the 75 return holds."""
from pathlib import Path
import json,re,sys,html,gzip,hashlib
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from clock.sites import cells
db=root/'measured/trunk'
def read(name):return json.loads((db/name).read_text())
def render(lib,out):
    data=read('summary.json')
    impacts=read('ff_returns.json')
    assert len(impacts['paths'])==75 and set(data['corners'])=={'TT','FF','SS'}
    proof=json.loads((root/'measured/clock/branches.json').read_text())
    assert proof['lef_sha256']==hashlib.sha256(lib.read_bytes()).hexdigest()
    shapes=cells(lib)
    names=re.findall(r'^TRUNK_CELL (\w+) (\w+) (\d+) (\d+) (\d+)$',gzip.decompress((db/'route.log.gz').read_bytes()).decode(),re.M)
    chart=[]
    keys=[]
    for i,(name,kind,left,bottom,width) in enumerate(names):
        width=int(width)
        x=int(left)-2592
        w,h,pins=shapes[kind+'_ASAP7_75t_R']
        assert (w,h,int(bottom))==(width,270,1192050)
        keys.append(name)
        chart.append(f'<g><title>{name} · {kind} · {w} nm</title><rect x="{x}" y="0" width="{w}" height="270" fill="#f1f6f7" stroke="#819caa" stroke-width="2"/>')
        for key in ('A','Y'):
            for a,b,c,d in pins[key]:
                chart.append(f'<rect x="{x+a}" y="{270-d}" width="{c-a}" height="{d-b}" fill="#79a6be"><title>{name}/{key} · M1</title></rect>')
        chart.append(f'<text x="{x+w/2}" y="346" text-anchor="middle" fill="#10374b" font-size="40" font-weight="600">{kind}</text>')
        chart.append(f'<text x="{x+w/2}" y="396" text-anchor="middle" fill="#466275" font-size="34">{w} nm</text></g>')
    assert len(keys)==3
    for a,b in zip(keys,keys[1:]):
        x1,y=data['via_centres_nm'][a]['Y']
        x2,y2=data['via_centres_nm'][b]['A']
        assert y==y2 and x2-x1==54
        chart.append(f'<path d="M{x1-2592} {1192320-y} h54" stroke="#ed8824" stroke-width="18" stroke-linecap="square"><title>54 nm · M2</title></path>')
    for name in keys:
        for pin,(x,y) in data['via_centres_nm'][name].items():
            c='#006e67' if x in (2637,4185) else '#732c69'
            chart.append(f'<circle cx="{x-2592}" cy="{1192320-y}" r="14" fill="{c}"><title>{name}/{pin} · ({x}, {y}) nm</title></circle>')
    def signed(k):
        typ='bad' if k<0 else 'ok'
        return f'<td class="{typ}">{k:+.1f}</td>'
    rows=[]
    for k in ('TT','FF','SS'):
        v=data['corners'][k]
        m=v['metrics']
        rows.append('<tr><th>'+k+'</th>'+signed(v['setup_ps'])+signed(v['hold_ps'])+f"<td>{v['max']['all_negative']}</td><td>{v['min']['all_negative']}</td>"+signed(m['setup_in_ps'])+signed(m['setup_out_ps'])+f"<td>{int(m['slew_violations']):,}</td></tr>")
    status='신규 상위 GDS 병합과 대조가 진행 중입니다.'
    if (db/'stream.json').is_file():
        stream=read('stream.json')
        status=f"상위 GDS에서 셀 {stream['gds_instances']:,}개와 비아 참조 {stream['gds_via_references']:,}개의 종류별 수량, 매크로 6개의 좌표와 방향을 DEF와 대조했습니다."
        if (db/'child.json').is_file():
            child=read('child.json')
            assert child['lane']['sorted_sha256']==child['read_back_from_parent']['sorted_sha256']!=child['accepted_R2']['sorted_sha256']
            status+=f" 레인 4개가 참조하는 셀의 GDS 요소 {child['lane']['elements']:,}개가 수정본과 모두 일치합니다. 저장 순서를 제외하고 중복까지 비교했습니다."
    common=''
    if (db/'rules.json').is_file():
        delta=read('rules.json')['setup_pins_rule_ps']
        common=f'공통 20% 핀 예산으로 따로 계산한 TT 셋업은 {delta:+.1f} ps입니다. '
    slew=read('slew.json')
    screen=read('hold_trial.json')
    proposed=read('drive_plan.json')
    paths={(p['start'],p['end']):p['values']['FF']['min'] for p in screen['points']}
    assert len(paths)==9 and sum(b>=0 for a,b in paths.values())==8
    counts=slew['pin_counts']
    assert sum(counts.values())==slew['nets']==171
    detail=f"인버터 출력 {counts['Y']}개, 레지스터 입력 {counts['D']}개, 인버터 입력 {counts['A']}개가 320 ps를 넘었습니다. 가장 느린 핀은 {html.escape(slew['worst_pin'])}이며, 전이 시간은 {slew['worst_slew_ps']:.3f} ps입니다."
    detail+=f" 인버터 출력 {counts['Y']}개 중 {proposed['planned']}개는 바로 옆의 채움 셀이나 디커플링 셀을 조정하면 신호 핀 위치를 유지한 채 INVx2로 바꿀 수 있습니다."
    ff=screen['corners']['FF']
    summary=f"기존 배선의 기생값을 유지하고 BUFx2를 HB2xp67로 교체한 별도 타이밍 시험입니다. 후보 9개 중 8개의 위반이 해소돼 전체 FF 홀드 위반이 {ff['before']}개에서 {ff['after']}개로 줄었습니다. 최악의 여유는 {ff['hold_ps']:+.1f} ps입니다. 이 변경은 배포한 클록 시험 GDS에 포함되지 않았습니다."
    values=[]
    for pt in impacts['paths']:
        result=paths.get((pt['start'],pt['end']))
        assert (result is not None)==bool(pt['screenable'])
        if result:assert result[0]==pt['ff_hold_ps']
        values.append([pt['lane'],pt['start'].split('/')[-1],pt['end'].split('/')[-1],pt['ff_hold_ps'],pt['tt_setup_ps'],pt['ss_setup_ps'],len(pt['buffers']),bool(pt['screenable']),result[1] if result else None])
    next_trial=''
    if (db/'drive_summary.json').is_file():
        trial=read('drive_summary.json')
        assert not trial['approved'] and trial['physical'] and not trial['exported_gds']
        next_trial='<section><h2>후속 시험본 · 인버터와 지연 셀 변경</h2><p>인버터 66개와 지연 셀 9개를 바꾸고 358,662개 셀의 배치 검사를 통과했습니다. 논리·매크로 인스턴스 15,070개의 핀 연결과 29,227개 신호망의 DEF 배선이 기존 배선본과 일치합니다.</p>'
        if 'regions' in trial:
            n=sum(rec['bytes']>0 for rec in trial['regions'].values())
            next_trial+=f'<p>추가 변경부 4곳 중 OpenROAD 위반을 기록한 구역은 {n}곳입니다.</p>'
        if (db/'landings.json').is_file():
            pad=read('landings.json')
            assert pad['local_drc_bytes']==0 and len(pad['centres_nm'])==2
            next_trial+='<p>레인 2의 net3232, net3976에서 M1 금속 겹침 위반이 한 건씩 발생했습니다. 두 곳의 핀 끝을 4 nm씩 보강한 후 해당 구역의 위반이 0건이 됐습니다. 보강한 배선은 별도 DEF 파일에 있습니다.</p>'
        if trial['corners']:
            if 'TT' in trial['corners']:
                delta=trial['corners']['TT']['slew_delta']
                next_trial+=f"<p>TT 전이 위반은 {delta['original']}개에서 <strong>{delta['current']}개</strong>로 줄었습니다. 인버터 출력 {delta['removed_y']}개가 기준을 충족했고 입력 {len(delta['new_inputs'])}개가 새로 기준을 넘었습니다.</p>"
            next_trial+='<p class="hint">아래 수치는 인버터와 지연 셀을 교체한 뒤 M1 보강 전에 재추출한 값입니다.</p>'
            next_trial+='<div class="scroll"><table><thead><tr><th>재추출 코너</th><th>셋업 (ps)</th><th>홀드 (ps)</th><th>홀드 미달</th><th>전이 위반</th></tr></thead><tbody>'
            for c,res in trial['corners'].items():
                next_trial+=f"<tr><th>{c}</th>"+signed(res['setup_ps'])+signed(res['hold_ps'])+f"<td>{res['min']['all_negative']}</td><td>{int(res['metrics']['slew_violations'])}</td></tr>"
            next_trial+='</tbody></table></div>'
        next_trial+='<p class="hint">채움 셀과 디커플링 셀을 조정해 전원 재검사가 필요합니다. 이 후속 시험본은 위의 상위 클록 시험 GDS와 구분됩니다.</p></section>'
    west=''
    if (db/'m1_summary.json').is_file():
        m=read('m1_summary.json')
        assert m['identical_spef_except_date'] and all(x['all_prior_endpoint_slacks_equal'] for x in m['corners'].values())
        next_trial=next_trial.replace('아래 수치는 인버터와 지연 셀을 교체한 뒤 M1 보강 전에 재추출한 값입니다.', 'M1 보강 후 29,227개 신호망을 재추출했습니다. 날짜를 제외한 SPEF와 TT·FF·SS 경로 여유가 보강 전과 일치했습니다.')
    if (db.parent/'west/summary.json').is_file():
        w=read('../west/summary.json')
        assert w['swaps']==73 and not w['approved'] and not w['exported_gds']
        pts=read('../west/plan.json')['plan']
        assert len(pts)==w['swaps'] and len(set(r['name'] for r in pts))==len(pts)
        west='<section><h2>후속 시험 · 긴 데이터 배선 73곳에 버퍼 추가</h2>'
        if 'TT' in w['corners']:
            result=w['corners']['TT']
            ch=result['slew_change']
            assert ch['targeted_cleared']==73 and ch['new']==0
            west+=f"<p>TT 전이 위반이 171개에서 인버터와 지연 셀 변경 후 112개로, 버퍼 삽입 후 <strong>{ch['current']}개</strong>로 줄었습니다. 대상 73개가 모두 기준을 충족했고 새 전이 위반은 없습니다.</p>"
            west+='<p>남은 위반은 인버터 출력 19개, 인버터 입력 11개, 레지스터 입력 9개입니다. 가장 느린 출력은 360.4 ps로 기준 320 ps를 40.4 ps 초과합니다.</p>'
        west+='<p>버퍼와 같은 면적의 디커플링 셀 73개를 교체했습니다. 전체 셀은 358,662개로 유지됐습니다. M2 배선은 82.782 µm 줄었고 비아는 146개 늘었습니다. 나머지 신호망 29,154개는 기존 배선과 일치합니다.</p>'
        if w['corners']:
            west+='<div class="scroll"><table><thead><tr><th>코너</th><th>내부 셋업</th><th>내부 홀드</th><th>셋업 미달</th><th>홀드 미달</th><th>전이 위반 전 → 후</th></tr></thead><tbody>'
            for c,z in w['corners'].items():
                change=z['slew_change']
                west+=f'<tr><th>{c}</th>'+signed(z['setup_ps'])+signed(z['hold_ps'])+f"<td>{z['max']['all_negative']}</td><td>{z['min']['all_negative']}</td><td>{change['previous']:,} → {change['current']:,}</td></tr>"
            west+='</tbody></table></div>'
            west+=f"<p class=\"hint\">여유 단위는 ps입니다. 블록 자체 입력 제약을 적용한 TT 셋업은 {result['metrics']['setup_in_ps']:+.1f} ps입니다."
            if 'common_tt_pin_setup_ps' in w:west+=f" 공통 입출력 예산 20%를 적용한 TT 핀 셋업은 {w['common_tt_pin_setup_ps']:+.1f} ps입니다."
            west+='</p>'
        if w['extracted_nets']:
            rc=w['parasitics']
            baseline=sum(v['original_fF'] for v in rc)
            split=sum(v['source_fF'] for v in rc)
            west+=f"<p>추출된 신호망 {w['extracted_nets']:,}개 중 분할한 73개 경로는 원래 수신 핀까지 모두 연결됩니다. 기존 구동 셀에 직접 연결된 배선 용량 합계는 {baseline:,.1f} fF에서 {split:,.1f} fF로 줄었습니다. 새 버퍼 뒤쪽의 배선과 셀 입력 용량은 이 수치에서 제외했습니다.</p>"
        west+='<h2 style="margin-top:20px">버퍼를 넣은 위치</h2><p class="hint">두 그림은 서로 다른 구역입니다. 단위는 µm이고 색은 버퍼 삽입 전의 TT 전이 여유를 나타냅니다. 각 사각형에 마우스를 올리면 신호와 좌표를 볼 수 있습니다.</p><div class="key"><span style="--tone:#893d63">−50 ps 미만</span><span style="--tone:#bc6616">−50 ~ −20 ps</span><span style="--tone:#147d79">−20 ps 이상</span></div>'
        west+='<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:14px">'
        for port,label,x1,x2,y1,y2 in [('D','레지스터 입력',440,485,55,72),('A','인버터 입력',305,365,28,42)]:
            rows0=[p for p in pts if p['end'].endswith('/'+port)]
            assert len(rows0)==w['targets'][port]
            west+=f'<div><b>{label} · {len(rows0)}개</b><svg style="min-width:0;width:100%" viewBox="0 0 430 202" aria-label="{label} 배치 좌표"><rect x="40" y="10" width="360" height="158" fill="#f1f6fa"/>'
            for i in range(3):
                west+=f'<g font-size="12" fill="#355269"><path d="M{40+180*i} 10v158M40 {10+79*i}h360" stroke="#d4e3e9"/><text x="{40+180*i}" y="187" text-anchor="middle">{x1+(x2-x1)*i/2:g}</text><text x="34" y="{14+79*i}" text-anchor="end">{y2-(y2-y1)*i/2:g}</text></g>'
            for p in rows0:
                x,y=p['x']/1000,p['y']/1000
                assert x1<=x<x+1.188<=x2 and y1<=y<y+.270<=y2
                color='#893d63' if p['slack']<-50 else '#bc6616' if p['slack']<-20 else '#147d79'
                tooltip=html.escape(f"{p['name']} · {p['end']} · ({x:.3f}, {y:.3f}) µm · {p['slack']:+.1f} ps")
                west+=f'<rect data-buffer="{p["name"]}" x="{40+360*(x-x1)/(x2-x1):.2f}" y="{10+158*(y2-y-.27)/(y2-y1):.2f}" width="{360*1.188/(x2-x1):.2f}" height="{158*.27/(y2-y1):.2f}" fill="{color}"><title>{tooltip}</title></rect>'
            west+='</svg></div>'
        west+='</div>'
        if w['regions']:
            n=sum(r['markers'] for r in w['regions'].values())
            west+=f'<p>두 구역의 OpenROAD 배선 규칙 위반은 {n}건입니다. 검사 사본에서 구역 밖 10 µm보다 먼 채움 셀과 디커플링 셀만 제외했습니다. 기생 성분과 타이밍은 원본 전체에서 추출했습니다.</p>'
        west+='<p class="hint">별도 시험본입니다. 전체 배선 규칙, 등가성 및 디커플링 감소에 따른 전원 영향 검사가 남아 있습니다. 아래 클록 GDS에는 이 수정이 반영되지 않았습니다.</p></section>'
    if (db.parent/'upper/summary.json').exists():
        upper=read('../upper/summary.json')
        assert upper['swaps']==20 and not upper['approved'] and upper['added_vias']==120
        adjusted=(db.parent/'adjusted/summary.json').exists() and 'TT' in read('../adjusted/summary.json')['corners']
        if adjusted:
            source=upper
            upper=read('../adjusted/summary.json')
            assert upper['access_repair']['parent_def_sha256']==source['digests']['6_final.def']
            assert upper['access_repair']['unchanged_signal_nets']==29318
        up='<section><h2>최신 시험 · M4 배선 20곳 추가 변경</h2>'
        up+='<p>아래 M2 배선 수정본에서 인버터 입력 11개와 레지스터 입력 9개에 버퍼를 더 넣었습니다. 두 단계 합계는 93개입니다. M4 배선은 20.988 µm 줄고 M2·M3 배선은 9.900 µm, 비아는 120개 늘었습니다. 다른 신호망 29,280개는 그대로입니다.</p>'
        if adjusted:
            mm=(upper['m2_added_nm']+upper['m3_added_nm'])/1000
            up=up.replace('9.900 µm',f'{mm:.3f} µm')
            up+='<p>첫 M4 시험에서 인버터와 레지스터 구역에 M2 끝 간격 위반이 3건씩 발생했습니다. 두 버퍼의 출력 배선을 72 nm와 36 nm 옮겼습니다. 전체 셀 위치와 외부 핀, 나머지 신호망 29,318개의 배선은 수정 전후에 일치했습니다.</p>'
        if upper['extracted_nets']:
            assert len(upper['parasitics'])==20
            up+='<p>29,320개 신호망을 추출하고 추가한 버퍼 20개의 양쪽 연결을 저항망에서 확인했습니다.</p>'
        if upper['corners']:
            ts=upper['corners']['TT']
            n=ts['slew_change']['current']
            up+=f'<p>1 GHz TT 전이 위반은 처음 171개에서 인버터·지연 셀 교체 후 112개, M2 변경 후 39개, M4 변경 후 <strong>{n}개</strong>입니다.</p>'
            up+='<div class="scroll"><table><thead><tr><th>코너</th><th>내부 셋업</th><th>내부 홀드</th><th>셋업 미달</th><th>홀드 미달</th><th>전이 해소</th><th>신규</th><th>잔여</th></tr></thead><tbody>'
            for k,item in upper['corners'].items():
                ch=item['slew_change']
                up+=f'<tr><th>{k}</th>'+signed(item['setup_ps'])+signed(item['hold_ps'])+f"<td>{item['max']['all_negative']}</td><td>{item['min']['all_negative']}</td><td>{ch['cleared']}</td><td>{ch['new']}</td><td>{ch['current']}</td></tr>"
            up+='</tbody></table></div>'
            up+=f"<p class=\"hint\">셋업과 홀드 여유의 단위는 ps입니다. 블록 자체의 TT 입력 셋업은 {ts['metrics']['setup_in_ps']:+.1f} ps, 출력 셋업은 {ts['metrics']['setup_out_ps']:+.1f} ps입니다."
            if 'common_tt_pin_setup_ps' in upper:up+=f" 공통 입출력 기준 TT 핀 셋업은 {upper['common_tt_pin_setup_ps']:+.1f} ps입니다."
            up+=' 완료된 측정만 표시했습니다.</p>'
        names={'register':'레지스터','inverter':'인버터'}
        up+='<p>OpenROAD 국소 검사 결과는 '+', '.join(names[k]+(' 구역 '+str(upper['regions'][k]['markers'])+'건' if k in upper['regions'] else ' 구역 검사 대기') for k in names)+'입니다. 주변 10 µm 안의 셀과 모든 신호 배선을 유지했습니다.</p>'
        up+='<p class="hint">전체 규칙 검사와 전원 및 논리 검증을 마치기 전의 시험 결과입니다. 기존 상위 GDS는 갱신하지 않았습니다.</p></section>'
        west=up+west
    if (db.parent/'ports/summary.json').exists():
        latest=read('../ports/summary.json')
        assert latest['swaps']==latest['m7_ports_unchanged']==19
        assert latest['parent_def_sha256']==upper['digests']['6_final.def']
        assert latest['unchanged_signals']==29301 and sum(latest['added_vias'].values())==174
        panel='<section><h2>출력 배선 19곳에 버퍼 추가 · 전체 112개</h2>'
        panel+='<p>긴 M6 배선 15개와 M4 배선 4개를 나눴습니다. 출력 포트와 M7 접속부, 다른 신호망 29,301개의 배선을 유지했습니다. 비아 174개를 추가했습니다.</p>'
        total=latest['regions']
        if len(total)==2:
            panel+=f"<p>OpenROAD 국소 검사에서 남쪽 11곳은 {total['south']['markers']}건, 북쪽 8곳은 {total['north']['markers']}건입니다. 두 구역의 검사 범위 밖에 있는 배선은 별도 검사가 필요합니다.</p>"
        if latest['extracted_nets']:
            assert latest['extracted_nets']==29339
            cap=latest['parasitics']
            assert len(cap)==19
            avg=lambda k:sum(x[k] for x in cap)/len(cap)
            panel+=f"<p>전체 29,339개 신호망에서 저항과 용량을 추출했습니다. 인버터 19개가 직접 구동하는 배선의 평균 용량은 {avg('original_fF'):.2f} fF에서 {avg('source_fF'):.2f} fF로 바뀌었습니다. 새 버퍼의 입력 용량과 별도로 집계한 배선 용량입니다.</p>"
        if 'TT' in latest['corners']:
            tc=latest['corners']['TT']
            panel+=f"<p><strong>1 GHz 일반 코너 전이 위반 171 → 112 → 39 → 19 → {tc['slew_change']['current']}개</strong></p>"
            panel+='<div class="scroll"><table><thead><tr><th>코너</th><th>내부 셋업</th><th>내부 홀드</th><th>셋업 미달</th><th>홀드 미달</th><th>전이 위반</th><th>부하 위반</th></tr></thead><tbody>'
            for k,z in latest['corners'].items():
                panel+=f'<tr><th>{k}</th>'+signed(z['setup_ps'])+signed(z['hold_ps'])+f"<td>{z['max']['all_negative']}</td><td>{z['min']['all_negative']}</td><td>{z['slew_change']['current']}</td><td>{int(z['metrics']['cap_violations'])}</td></tr>"
            panel+="</tbody></table></div>"
            panel+=f"<p>셋업과 홀드 여유는 ps 단위입니다. 자체 입력 조건 TT 셋업은 {tc['metrics']['setup_in_ps']:+.1f} ps, 출력 셋업은 {tc['metrics']['setup_out_ps']:+.1f} ps입니다."
            if 'common_tt_pin_setup_ps' in latest:panel+=f" 공통 입출력 조건의 TT 핀 셋업은 {latest['common_tt_pin_setup_ps']:+.1f} ps입니다."
            pending=[c for c in ['FF','SS'] if c not in latest['corners']]
            if pending:panel+=' 다음 코너의 재검사가 남았습니다. '+', '.join(pending)+'.'
            panel+='</p>'
        panel+='<p class="hint">시험용 ODB와 DEF 기준입니다. 디커플링 셀 112개를 대체한 영향, 상위 블록 전체의 배선 규칙, 등가성 및 타이밍을 검증해야 합니다. 기존 GDS는 이전 클록 배선 단계입니다.</p></section>'
        west=panel+west.replace('최신 시험 · M4 배선','93개 버퍼 시험 · M4 배선')
    text=(root/'trunk/preview.html').read_text()
    for k,v in dict(west=west,geometry=''.join(chart),records=''.join(rows),status=status,common=common,detail=detail,summary=summary,next=next_trial,values=json.dumps(values).replace('<',r'\u003c')).items():
        text=text.replace('<!--'+k+'-->',v)
    assert '<!--' not in text
    (out/'NPU-flash-clock-KO.html').write_text(text)
if __name__=='__main__':render(*map(Path,sys.argv[1:]))

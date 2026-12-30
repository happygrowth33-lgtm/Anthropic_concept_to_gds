"""Standalone, offline comparison of extracted interface timing and the two DEF paths."""
import html,json,sys
from pathlib import Path
from compare import load
here=Path(__file__).resolve().parent
def valid_comparison(measured):
    def read(name):
        return json.loads((measured/name).read_text())
    def signed(x):return f'{x:+.1f}'.replace('-','−')
    def grid(labels,records):
        heads=''.join(f'<th>{x}</th>' for x in labels)
        body=''.join('<tr><th>'+str(k)+'</th>'+''.join(f'<td>{v}</td>' for v in values)+'</tr>' for k,*values in records)
        return f'<div class="scroll"><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>'
    doc=read('valid/summary.json')
    assert not doc['approved'] and not doc['parent_gds_changed']
    clocks=doc['corners']
    checks=doc['checks']
    parts=['<h3>두 번째 레인 GDS 검사</h3>']
    if 'drc' in checks:
        result=read('valid/drc_delta.json')
        values=checks['drc']
        assert result['baseline']==read('drc_delta.json')['baseline']
        parts.append(f"<p>ASAP7 규칙 {values['rules_checked']}개를 {values['windows']}개 구역에 적용했습니다. R2와 좌표별로 대조해 표식 {result['additions']}개가 추가되고 {result['removals']}개가 사라졌습니다. 현재 표식 {values['violations']:,}개 중 {values['wires']:,}개가 배선에 있습니다. 프로젝트 예외에 포함되지 않는 배선 및 전원 표식은 {sum(result['outside_exceptions_or_power'].values())}개입니다.</p>")
    if 'route' in checks:
        r=checks['route']
        parts.append(f"<p>OpenROAD로 전체 {r['count']}개 구역을 별도로 검사했습니다. 이 중 위반을 보고한 구역은 {r['nonempty_reports']}개입니다.</p>")
    else:
        parts.append('<p class="note">이 시험본의 OpenROAD 전체 구역 교차 검사는 아직 끝나지 않았습니다.</p>')
    parts.append('<h3>상위 클록을 유지한 경우</h3><p>레인과 상위 블록의 내부 여유를 1 GHz 기준으로 표시했습니다. 단위는 ps입니다. 음수는 기준 미달입니다.</p>')
    records=[]
    for c,d in clocks.items():
        s=d['child']
        p=d['parent']
        records.append([c,signed(s['setup_reg_ps']),signed(s['hold_reg_wns_ps']),int(s['slew_violations']),signed(p['setup_ps']),signed(p['hold_ps'])])
    parts.append(grid(['코너','레인 셋업','레인 홀드','레인 전이 위반','상위 셋업','상위 홀드'],records))
    parts.append('<h3>클록 변경에 따른 상위 블록 TT 결과</h3><p>상위 배선의 기존 기생값을 사용했습니다. 셀 수는 각 시험에서 교체한 전체 수입니다.</p>')
    trials=[('기존',clocks['TT']['parent']),('19개',clocks['TT']['screen'])]
    for filename in ('paired','matched','capture_timing'):
        path='clock/'+filename+'.json'
        if (measured/path).exists():
            data=read(path)
            assert not data['approved'] and not data['parent_gds_changed']
            trials.append((str(data['count'])+'개',data['corners']['TT']))
    fields=['교체 셀','셋업 (ps)','홀드 (ps)','셋업 미달 단자','홀드 미달 단자']
    def row(name,p):
        return [name,signed(p['setup_ps']),signed(p['hold_ps']),p['max']['all_negative'],p['min']['all_negative']]
    parts.append(grid(fields,[row(name,p) for name,p in trials]))
    if trials[-1][0]=='31개':
        a=trials[-1][1]
        assert a['transfers']=={'max':{'link_to_gate':4},'min':{'adapter_to_link':4}}
        parts.append('<p>31개를 교체한 경우 레인과 링크 사이의 3,032개 단자에서 양방향 셋업과 홀드를 모두 충족했습니다. 상위 전체에는 링크에서 클록 게이트로 가는 셋업 위반 4개와 어댑터에서 링크로 가는 홀드 위반 4개가 남았습니다.</p>')
    if (measured/'trunk/summary.json').is_file():
        geo=read('trunk/summary.json')
        assert not geo['approved']
        parts.append('<h3>공통 클록 가지를 다시 배선하고 추출한 결과</h3>')
        msg='31개 셀을 교체하고, 어댑터와 제어 레지스터로 가는 클록 버퍼 하나를 세 개로 나눴습니다. 상위 블록의 배선을 다시 추출했습니다.'
        if (measured/'trunk/stream.json').is_file():
            msg+=' 새 상위 GDS(npu_flash_end-clock-trial.gds.gz)에 수정한 레인 4개와 새 클록 배선을 함께 반영했습니다. 이전 R2 파일은 별도로 보존했습니다.'
        else:
            msg+=' 새 상위 GDS를 검증 중입니다.'
        parts.append('<p>'+msg+'</p>')
        rows=[row(k,s) for k,s in geo['corners'].items()]
        if rows:parts.append(grid(['코너',*fields[1:]],rows))
        parts.append(f"<p class=\"note\">변경 부위 {len(geo['regions'])}곳을 교차 검사해 위반이 있는 곳은 {sum(r['bytes']>0 for r in geo['regions'])}곳입니다. 상위 전체의 규칙 검사와 최종 검증은 남아 있습니다.</p>")
    return '\n'.join(parts)

def draw(name,a,b):
    if name=='net18464':
        x0,x1,y0,y1=89000,157000,539000,646000
    elif name=='net21481':
        x0,x1,y0,y1=0,81000,909000,1025000
    elif name=='net18656':
        x0,x1,y0,y1=0,79000,539000,648000
    else:
        assert name=='net25178'
        x0,x1,y0,y1=89300,93000,776000,1025500
    def xy(x,y):
        return 36+230*(float(x)-x0)/(x1-x0),14+274*(y1-float(y))/(y1-y0)
    parts=[f'<svg role="img" aria-label="{name} 배선 비교" viewBox="0 0 292 316" xmlns="http://www.w3.org/2000/svg"><rect x="36" y="14" width="230" height="274" rx="3" fill="#fcfcfb"/>']
    for low,top in [(546912,778464),(781920,1013472)]:
        if low>=y1 or top<=y0:continue
        left,hi=xy(max(x0,7344),min(top,y1));right,lo=xy(min(x1,151200),max(y0,low))
        parts.append(f'<rect x="{left:.1f}" y="{hi:.1f}" width="{right-left:.1f}" height="{lo-hi:.1f}" fill="#e9eef2"/>')
    for j in range(5):
        x=36+j*57.5;y=14+j*68.5
        parts.append(f'<path d="M{x} 14V288 M36 {y}H266" fill="none" stroke="#ccdae0" stroke-dasharray="2 4"/>')
    for side,points,col in [('old',a,'#b45309'),('new',b,'#02776c')]:
        parts.append(f'<g class="{side}" stroke="{col}" stroke-linecap="round" fill="{col}" opacity=".88">')
        count=0
        for p in points:
            plane,x,y,kind,*extra=p
            X,Y=xy(x,y)
            if kind=='wire':
                U,V=xy(*extra)
                parts.append(f'<path d="M{X:.2f} {Y:.2f} L{U:.2f} {V:.2f}" stroke-width="2.1"><title>{plane} · {x},{y} → {extra[0]},{extra[1]} nm</title></path>')
                count+=1
            elif kind=='via':
                parts.append(f'<circle cx="{X:.2f}" cy="{Y:.2f}" r="1.7"><title>{extra[0]} · {x},{y} nm</title></circle>')
        assert count>0
        parts.append('</g>')
    for x,y,n,anchor in [(36,305,x0/1000,'start'),(266,305,x1/1000,'end'),(32,18,y1/1000,'end'),(32,291,y0/1000,'end')]:
        parts.append(f'<text x="{x}" y="{y}" font-size="9" fill="#536876" text-anchor="{anchor}">{n:g}</text>')
    parts.append('</svg>')
    return ''.join(parts)
def make(q,base,out):
    report=json.loads((here/'measured/summary.json').read_text())
    targets=set(report['geometry']['signals'])
    new=Path((q/'stage').read_text().strip())/'results/asap7/npu_rd_lane/base/6_final.def'
    a,other,w0=load(base/'6_final.def',targets)
    b,same,w1=load(new,targets)
    assert a==report['geometry']['source_def'] and b==report['geometry']['trial_def'] and other==same==report['geometry']['unchanged_def']
    graphs=[]
    for k in sorted(targets):
        r=report['geometry']['signals'][k]
        first=r['original'];second=r['trial']
        delta=(1-second['wire_fF']/first['wire_fF'])*100
        specs=[('배선 길이 (µm)','nm',1000),('비아 수','via',1),('배선 용량 (fF)','wire_fF',1)]
        metrics=''.join(f"<tr><th>{n}</th><td>{first[f]/div:g}</td><td>{second[f]/div:g}</td></tr>" for n,f,div in specs)
        graphs.append(f'''<section><div class="spaced"><h3>{k}</h3><strong>용량 {delta:.1f}% 감소</strong></div><p class="term">{first["driver"]} → {first["loads"][0]}</p>{draw(k,w0[k],w1[k])}<table><thead><tr><th>측정 항목</th><th>기존 R2</th><th>수정안</th></tr></thead><tbody>{metrics}</tbody></table></section>''')
    extension=''
    valid_path=here/'measured/valid.json'
    if valid_path.exists():
        v=json.loads(valid_path.read_text())
        assert v['corner']=='TT' and v['checks']['connect']['clean'] and not v['approved']
        valid_def=Path((q.parent/'valid/stage').read_text().strip())/'results/asap7/npu_rd_lane/base/6_final.def'
        names={'net18656','net21481'}
        vd,other,v0=load(new,names)
        vd2,other2,v1=load(valid_def,names)
        assert vd==b and vd2==v['digests']['6_final.def'] and other==other2==v['unrelated_def_sha256']
        panels=[]
        for k in sorted(names):
            a0,a1=[row for row in v['signals'] if row[0]==k]
            assert a0[2:4]==a1[2:4]
            desc=('배선 길이 (µm)','비아 수','배선 용량 (fF)')
            table=''.join(f'<tr><th>{label}</th><td>{a0[i]:g}</td><td>{a1[i]:g}</td></tr>' for i,label in enumerate(desc,4))
            panels.append(f'<section><div class="spaced"><h3>{k}</h3><strong>용량 {(1-a1[6]/a0[6])*100:.1f}% 감소</strong></div><p class="term">{a0[2]} → {a0[3]}</p>{draw(k,v0[k],v1[k])}<table><thead><tr><th>측정 항목</th><th>기존 배선</th><th>추가 수정안</th></tr></thead><tbody>{table}</tbody></table></section>')
        def signed(x):return f'{x:+.1f}'.replace('-','−')
        times=[r for r in v['interface'] if r['start'].endswith('/wr_v_o')]
        assert len(times)==4
        before=report['corners']['TT']['parent_trial']
        after=v['parent']
        test=v.get('screen')
        extra=''
        if test is not None:
            extra=f"<p><strong>상위 클록 셀 19개도 교체한다고 가정하면</strong> TT 내부 셋업 {signed(test['setup_ps'])}ps, 홀드 {signed(test['hold_ps'])}ps입니다. 셋업 위반 단자는 {test['max']['all_negative']}개, 홀드 위반 단자는 {test['min']['all_negative']}개입니다. 이 가정은 위 표와 두 번째 GDS에 반영하지 않았습니다.</p>"
        table=''.join(f'<tr><th>{i}번</th><td>{signed(r["old_ps"])}</td><td>{signed(r["new_ps"])}</td><td>{signed(r["change_ps"])}</td></tr>' for i,r in enumerate(times))
        if (here/"measured/valid/summary.json").is_file():extra=valid_comparison(here/"measured")
        extension=f"""<section style="margin-top:22px"><h2>두 번째 시험 · 쓰기 유효 신호 wr_v_o 추가 수정</h2>
        <p>첫 번째 시험에서 바꾼 주소선을 유지하고 유효 신호의 두 구간을 다시 배선했습니다. 상위 클록은 원래 상태로 유지했습니다. 아래는 TT에서 측정한 결과입니다.</p>
        <div class="metrics"><div>상위 내부 셋업 (ps)<b>{signed(before['setup_ps'])} → {signed(after['setup_ps'])}</b></div><div>상위 내부 홀드 (ps)<b>{signed(before['hold_ps'])} → {signed(after['hold_ps'])}</b></div></div>
        <div class="scroll"><table><thead><tr><th>wr_v_o</th><th>주소만 수정 (ps)</th><th>추가 수정 (ps)</th><th>셋업 변화 (ps)</th></tr></thead><tbody>{table}</tbody></table></div>
        {extra}<p class="note">두 번째 시험 GDS의 연결과 외부 핀 방향을 확인했습니다. 위의 배선 보기 버튼으로 두 시험의 표시를 함께 전환할 수 있습니다.</p></section><div id="validMaps" class="maps">{''.join(panels)}</div>"""
    drc='독립 GDS 규칙 검사 진행 중'
    if report['checks'].get('drc'):
        test=report['checks']['drc']
        drc=f"전체 {test['windows']}구역, {test['rules_checked']}개 규칙 검사 완료 · 배선 표식 {test['wires']:,}개"
    clock=json.loads((here/'measured/clock/summary.json').read_text())['candidates']['balanced']
    assert clock['count']==19 and [clock['corners'][c]['min']['all_negative'] for c in ('TT','FF','SS')]==[46,383,206]
    rows=[]
    for c,m in clock['corners'].items():
        a=report['corners'][c]['parent_trial']
        values=[f"{m[k]:+.1f}".replace('-', '−') for k in ('setup_ps','hold_ps')]
        values+=[f"{a[k]['all_negative']:,} → {m[k]['all_negative']:,}" for k in ('max','min')]
        rows.append('<tr><th>'+c+'</th>'+''.join('<td>'+x+'</td>' for x in values)+'</tr>')
    if 'drc' in report['checks']:
        delta=json.loads((here/'measured/drc_delta.json').read_text())
        drc+=f" · 기존 대비 추가 {delta['additions']:,}개, 제거 {delta['removals']:,}개. 프로젝트 예외 밖 배선 및 전원 표식 {sum(delta['outside_exceptions_or_power'].values()):,}개."
    check=here/'measured/route_checks.json'
    if check.exists():
        r=json.loads(check.read_text())
        assert r['full_coverage'] and r['odb_sha256']==report['digests']['6_final.odb']
        drc+=f" OpenROAD 교차 검사에서 {len(r['regions'])}개 구역 중 위반을 보고한 구역은 {r['nonempty_reports']}개입니다."
    body=(here/'viewer.html').read_text().replace('<!--clockrows-->',''.join(rows)).replace('<!--graphs-->',''.join(graphs)).replace('<!--drc-->',html.escape(drc)).replace('/*metrics*/',json.dumps(report['corners'],ensure_ascii=False))
    (out/'NPU-address-KO.html').write_text(body.replace('<!--valid-->',extension))
if __name__=='__main__':make(*map(Path,sys.argv[1:]))

"""Track the same 2 by 2 um window across all saved detailed-route snapshots."""
import csv, gzip, hashlib, json, re, sys
from pathlib import Path
from collections import Counter
from html import escape
from east_detail import coord, rules, out
here=Path(__file__).resolve().parent

def load(d,ref):
    name=d/f"5_route_drc.rpt-{ref['pass_number']-1}.rpt.gz"
    data=gzip.decompress(name.read_bytes())
    assert hashlib.sha256(data).hexdigest()==ref['source_sha256']
    points=[]
    parts=data.decode().split('violation type: ')[1:]
    assert len(parts)==ref['counts'].get('total',0)
    for row in parts:
        a,b,c,e,layer=coord.search(row).groups()
        x,y=round((float(a)+float(c))/2,6),round((float(b)+float(e))/2,6)
        if not (174<=x<176 and 30<=y<32):continue
        rule=row.splitlines()[0]
        srcs=sorted(t.removeprefix('net:') for t in row.splitlines()[1].replace('\\','').split()[1:])
        points.append(dict(x=x,y=y,layer=layer,rule=rules.get(rule,rule),sources=srcs))
    return dict(total=len(parts),window=len(points),sha256=ref['source_sha256'],points=points,
                layer=Counter(r['layer'] for r in points),rules=Counter(r['rule'] for r in points),
                pairs=Counter(' ↔ '.join(r['sources']) for r in points),nets=Counter(n for r in points for n in set(r['sources'])))

def main(dest):
    ref=json.loads((out/'comparison.json').read_text())
    data={}
    rows=[]
    turns=sorted({r['pass_number'] for k in ('stagger','pair') for r in ref[k]})
    for i in turns:
        for label,d in [('stagger',out.parents[1]),('pair',out)]:
            item=next((row for row in ref[label] if row['pass_number']==i),None)
            if item is None:continue
            info=load(d,item)
            data[f'{label}-{i}']=info
            print(i,label,info['total'],info['window'],info['layer'])
            for v in info['points']:
                rows.append([i,'기존 배치' if label=='stagger' else '뱅크 2개 이동',v['x'],v['y'],v['layer'],v['rule'],' ↔ '.join(v['sources'])])
    p=data['pair-16']
    assert p['window']==66 and p['total']==105 and p['layer']['M4']==23
    assert p['rules']['Short']==20 and p['rules']['eolKeepOut']==36 and len(p['pairs'])==20
    assert all(30.240<=r['y']<34.560 for r in p['points'])
    assert p['nets']['pd_data[49]']==14 and p['nets']['pw_data[444]']==13
    assert len(p['nets'])==30
    report=dict(window_um=[174,30,176,32],criterion='Half-open range on each marker centre. Fixed after locating the pass 16 M4 peak. All routing and cut layers.',runs=data)
    (out/'channel_map.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    with (dest/'NPU-HBM-channel-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['완료 차수','배치','중심 X (µm)','중심 Y (µm)','층','규칙','관련 신호 또는 셀'])
        writer.writerows(rows)
    page=here/'channel_map.html'
    if page.is_file():
        js=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
        latest=max(r['pass_number'] for r in ref['pair'])
        item=data['pair-'+str(latest)]
        last=ref['paired'][-1]
        summary=(f"{last['pass_number']}차 전체 위반은 기존 {last['stagger']:,}건, 두 뱅크 이동안 {last['pair']:,}건입니다. "
                 f"같은 2×2 µm 구역에서 이동안은 16차 66건에서 {latest}차 <strong>{item['window']}건</strong>으로 바뀌었습니다. "
                 f"{latest}차 이동안의 전체 위반은 {item['total']:,}건입니다.")
        options=''.join(f'<option value="{i}"'+(' selected' if i==latest else '')+f'>{i}차</option>' for i in turns)
        # Show the full layout, including violations outside the fixed map window.
        fixed=''
        snapshots={}
        for turn in sorted((v['pass_number'] for v in ref['pair'] if v['pass_number']>=26)):
            snap=data[f'pair-{turn}']
            raw=gzip.decompress((out/f'5_route_drc.rpt-{turn-1}.rpt.gz').read_bytes())
            assert hashlib.sha256(raw).hexdigest()==snap['sha256']
            all_markers=[]
            for rec in raw.decode().split('violation type: ')[1:]:
                left,btm,right,top,layer=coord.search(rec).groups()
                x,y=round((float(left)+float(right))/2,6),round((float(btm)+float(top))/2,6)
                label=rec.splitlines()[0]
                signals=[s.split(':',1)[-1] for s in rec.splitlines()[1].replace(chr(92),'').split()[1:]]
                one=signals[0] if signals else ''
                two=' · '.join(signals[1:])
                kind={'Short':'단락','Metal Spacing':'간격'}.get(rules.get(label,label),label)
                within=174<=x<176 and 30<=y<32
                all_markers.append([layer,kind,one,two,left,btm,right,top,x,y,'안' if within else '밖'])
            assert len(all_markers)==snap['total'] and sum(r[-1]=='안' for r in all_markers)==snap['window']
            all_markers.sort(key=lambda r:(r[1]!='단락',r[0],r[8]))
            snapshots[turn]=all_markers
            if turn==26:assert len(all_markers)==6 and snap['rules']=={'Short':4}
            if turn==31:
                assert Counter((r[0],r[1]) for r in all_markers)=={('M2','간격'):1,('M4','간격'):2}
                common=set(map(tuple,snapshots[26])) & set(map(tuple,all_markers))
                assert len(common)==1 and set(next(iter(common))[2:4])=={'VSS','clknet_1_1_0_clk_regs'}
            with (dest/f'NPU-HBM-pass{turn}-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f)
                w.writerow(['배선층','위반','대상 1','대상 2','최소 X (µm)','최소 Y (µm)','최대 X (µm)','최대 Y (µm)','중심 X (µm)','중심 Y (µm)','2×2 µm 구역'])
                w.writerows(all_markers)
        if snapshots:
            all_markers=snapshots[latest]
            fixed=f'<section><h2>{latest}차 뱅크 이동안의 위반 {len(all_markers)}건 전체</h2>'
            if 31 in snapshots:
                fixed+='<p>26차에 지도 안에서 관측한 단락 4건은 31차에 모두 사라졌습니다. M4 접지선과 클록선 사이의 간격 위반은 두 차수에서 좌표까지 같았습니다. M2의 pw_data[496] 위반은 중심이 위로 0.540 µm 이동했고, M4의 p_d[252] 위반이 새로 나타났습니다.</p>'
            if (out/'clock_gap.json').exists():
                gap=json.loads((out/'clock_gap.json').read_text())
                assert gap['snapshots'][:5]==[26,31,36,41,46] and gap['deficit_nm']==12
                fixed+='<h3>반복된 M4 간격 위반</h3><p>26·31·36·41·46·51차 보고서에서 VSS와 clknet_1_1_0_clk_regs가 같은 위치에서 충돌했습니다. 클록 규칙 CTS_NDR_0은 간격 48 nm를 요구합니다. 당시 간격은 36 nm로 <strong>12 nm 부족</strong>했습니다.</p>'
                fixed+='<p class="hint">이 표는 간격이 부족했던 중간 단계입니다. 최종 집계는 위치 보고서가 없는 마지막 반복까지 반영합니다.</p>'
            fixed+='<div style="overflow:auto"><table><thead><tr><th>층</th><th>위반</th><th>대상 1</th><th>대상 2</th><th>중심 X</th><th>중심 Y</th><th>지도</th></tr></thead><tbody>'
            for layer,kind,one,two,*rest in all_markers:
                fixed+=f'<tr><td>{escape(layer)}</td><td>{escape(kind)}</td><td>{escape(one)}</td><td>{escape(two)}</td><td>{rest[4]:.4f}</td><td>{rest[5]:.4f}</td><td>{rest[6]}</td></tr>'
            fixed+=f'</tbody></table></div><p class="hint">중심 좌표 단위는 µm입니다. 표는 위의 선택과 관계없이 좌표가 저장된 마지막 차수인 {latest}차를 보여 줍니다.</p></section>'
        html=page.read_text().replace('<!--full26-->',fixed).replace('/*data*/',js).replace('<!--turns-->',options).replace('<!--headline-->',summary)
        if (out/'final_route.json').exists():
            done=json.loads((out/'final_route.json').read_text())
            assert done['pass_number']==54 and done['detailed_route_violations']==0 and done['antenna_pins']==done['antenna_nets']==0
            lead='<strong>54차 최종 배선 위반 0건 · 안테나 위반 0건</strong> · 두 뱅크 이동안의 라우팅 시간은 7시간 17분 48초입니다. '
            approved=False
            if done['placement_checked']:lead+='저장본의 외부 포트 10,058개와 SRAM 24개가 배치 계획과 일치했습니다. 전원망 연결도 확인했습니다. '
            if done.get('stream_checked'):
                lead+=f"클록의 M2 배선 {done['clock_detour_m2_nm']} nm 구간에서 M4 간격 문제를 해소했습니다. 시험 GDS와 DEF에서 셀 {done['gds_instances']:,}개와 전원망을 포함한 비아 {done['via_references']:,}개를 대조했습니다. SRAM 내부 도형은 포함되지 않습니다."
            if done.get('connectivity',{}).get('clean'):
                lead+=' 핀 금속 처리 후 GDS와 넷리스트의 29,280개 망과 197,740개 핀을 대조했고 단선·단락은 0건입니다. 18개 위치 구간에서 신호 핀 10,056개도 확인했습니다.'
            if done.get('corners'):
                lead+='</p><h3>배선 추출 후 1 GHz 타이밍</h3><div style="overflow:auto"><table><thead><tr><th>코너</th><th>자체 셋업</th><th>자체 홀드</th><th>내부 셋업</th><th>내부 홀드</th><th>공통 핀 셋업</th><th>전이 위반</th><th>부하 위반</th></tr></thead><tbody>'
                for corner,m in done['corners'].items():
                    lead+=f'<tr><td>{corner}</td>'
                    for key in ['setup_wns_ps','hold_wns_ps','setup_reg_ps','hold_reg_wns_ps','setup_pins_rule_ps']:
                        lead+=f'<td>{m[key]:+.1f}</td>'
                    lead+=f"<td>{m['slew_violations']}</td><td>{m['cap_violations']}</td></tr>"
                lead+='</tbody></table></div><p class="hint">시간 단위는 ps입니다. 자체 수치는 블록 고유 조건을 적용한 전체 경로의 최악 여유입니다. 공통 핀 수치는 인접 블록에 200 ps를 배정합니다. SS 내부 셋업 위반은 SRAM 읽기 경로 1건입니다. '
                if len(done.get('direction_check',{}))==3:lead+='포트의 이름 범위를 좁혀 방향 경고를 제거한 뒤에도 세 코너의 측정값은 같았습니다. '
                decision=out.parent/'validation/decision.txt'
                approved=decision.is_file() and decision.read_text().startswith('npu_hbm_end | npu_hbm_end_asap7_1000_cg_pair | accepted | ')
                if approved:
                    lead+='</p><h3>프로젝트 승인 결과</h3><p>두 단계의 등가성 검사를 통과했습니다. 전압 강하는 21.58 mV로 한도 35 mV 이내입니다. 독립 검사에서 전원망 표식은 0건이며 배선 표식 10,572건은 기존 프로젝트 예외에 해당합니다. 셀 내부 표식은 8,638건입니다.</p><p>SS 내부 셋업이 33.2 ps 부족하며 SS 전이 위반 4건이 남았습니다. 강화 조건에서는 TT 및 FF 내부 홀드가 각각 0.7 ps, 4.7 ps 부족합니다. SRAM 24개는 4종의 추상 모델이며 내부 레이아웃과 전압 강하 계산용 매크로 소비 전력은 반영되지 않았습니다.</p><p>'
                else:lead+='이 결과는 프로젝트 정식 승인 전의 시험 결과입니다.</p><p>'
            lead+='공통된 차수와 중간 위반 위치는 아래에서 비교할 수 있습니다.</p><p>'
            html=html.replace('상세 배선 진행 중','두 뱅크 이동안 프로젝트 승인 완료' if approved else '두 뱅크 이동안 상세 배선 완료 · 미승인').replace('SRAM 뱅크 사이에 집중된 배선 위반','SRAM 뱅크 이동 전후의 배선 결과').replace(summary,lead+summary)
        (dest/'NPU-HBM-channel-KO.html').write_text(html)
if __name__=='__main__':main(Path(sys.argv[1]))

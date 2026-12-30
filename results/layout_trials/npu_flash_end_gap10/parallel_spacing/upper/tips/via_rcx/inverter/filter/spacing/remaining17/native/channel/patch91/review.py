"""Draw the edited geometry at a common nm scale and index all nets with SS slew violations."""
from pathlib import Path
from html import escape
import csv,json,re,sys
if not __debug__:raise RuntimeError()
def load(p):
    return json.loads(p.read_bytes())
def plot(version,y,gap):
    yp=1344720-y
    tip=yp+27
    last=1344720-1344545
    assert last-tip==gap
    stroke='#be4729' if gap<40 else '#007960'
    def r(x,y,w,h,fill):
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'
    label='수정 전' if version==3 else '수정 후'
    body=f'<div class="panel"><header><strong>R{version} · {label}</strong><b style="color:{stroke}">{gap} nm</b></header>'
    body+=f'<svg viewBox="0 0 384 294" aria-label="R{version} M5 끝 간격 {gap} 나노미터" role="img">'
    body+=r(0,0,384,294,'#f2f6f9')
    for x in range(15,384,48):
        body+=f'<path d="M{x} 0V294" stroke="#d5e0e7" stroke-dasharray="3 5"/>'
    a,b='#175995','#118171'
    body+=r(51,yp-27,24,294-yp+27,a)+r(147,0,24,tip,a)+r(40,yp-16,142,32,'#74addb')
    body+=r(195,last,24,294-last,b)+r(243,0,24,219,b)+r(339,165,24,86,b)+r(232,176,142,32,'#70c7b7')
    for x,h in [(63,yp),(159,yp),(255,192),(351,192)]:
        body+=r(x-12,h-16,24,32,'#233e54')
    for h in [tip,last]:
        body+=f'<path d="M171 {h}h24" stroke="{stroke}" stroke-width="2"/>'
    body+=f'<path d="M184 {tip}V{last}" stroke="{stroke}" stroke-width="2"/>'
    body+='<g fill="#fff" font-size="12" font-weight="700" text-anchor="middle"><text x="159" y="19">90</text><text x="255" y="19">91</text></g>'
    body+='<path d="M297 260v8m0-4h60m0-4v8" fill="none" stroke="#39556c" stroke-width="2"/><text x="327" y="283" text-anchor="middle" font-size="12" fill="#39556c">60 nm</text></svg></div>'
    return body

def build(out,base,defpath,tech):
    doc=load(base/'r4.json')
    ss=load(base/'ss.json')
    area=load(base/'bands-r4.json')
    assert doc['layout']==load(base/'channel.json')['source_flash']
    assert area['remaining']==2686 and not area['added'] and len(area['removed'])==2
    assert ss['affected_nets']==1561 and ss['connected_slew_markers']==2334 and ss['max_ps']=='515.4'
    route=defpath.read_text()
    assert doc['after'] in route
    assert 'NEW M5 ( 127740 1344492 ) RECT ( -12 -21 12 53 )' in route
    assert '+ ROUTED M6 ( 127788 1344528 ) ( 127884 * )' in route
    assert 'RECT -0.012 -0.027 0.012 0.027' in tech.read_text()
    before,after=[int(re.search(r'M6 \( 127596 (\d+) \)',doc[k])[1]) for k in ['before','after']]
    assert after-before==64
    diagrams=plot(3,before,20)+plot(4,after,84)
    with (base/'ss-nets.csv').open() as fp:rows=list(csv.DictReader(fp))
    assert len(rows)==1561 and sum(int(r['violation_count']) for r in rows)==2334
    table=''
    for row in rows:
        name,pin,label=map(escape,[row['net'],row['worst_pin'],row['connected_pins']])
        count=int(row['violation_count'])
        val=float(row['worst_ps'])
        assert count>=1 and val>=320
        table+=f'<tr data-n="{count}"><td><details><summary>{name}</summary><small>{label}</small></details></td><td>{count}</td><td>{val:.1f}</td><td>{pin}</td></tr>\n'
    doc="""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>R4 플래시 배선과 전이시간 분석</title>
<style>
*{box-sizing:border-box}body{background:#f2f6f9;color:#173149;margin:0;font:16px/1.62 system-ui,sans-serif;word-break:keep-all}
main{margin:auto;max-width:980px;padding:25px 16px 52px}section{background:white;padding:clamp(15px,3vw,30px);border:1px solid #d6e2ea;margin:16px 0;border-radius:15px}
h1,h2{line-height:1.3;margin:4px 0 12px}h1{font-size:clamp(25px,5vw,37px)}h2{font-size:21px}p{margin:10px 0}small,aside{color:#4c6377}aside{font-size:14px}strong{font-weight:750}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.panel{min-width:0}header{display:flex;justify-content:space-between;align-items:center;margin:10px 0}
svg{width:100%;display:block;border-radius:8px}input,select{border:1px solid #9fb4c5;background:#fff;color:inherit;border-radius:8px;font:inherit;padding:8px;max-width:100%}input{flex:1;min-width:150px}
output{display:block;font-size:15px;color:#006657;font-weight:bold;margin:14px 0}.filters{display:flex;gap:9px;flex-wrap:wrap}.scroll{overflow:auto;max-height:58vh}
table{width:100%;min-width:560px;font-size:14px;border-collapse:collapse;text-align:left;table-layout:fixed}th,td{padding:10px 7px;border-bottom:1px solid #dfebf0;vertical-align:top;overflow-wrap:anywhere;word-break:break-word}
th{position:sticky;top:0;background:#eaf1f6}th:nth-child(2),th:nth-child(3){width:81px}td:nth-child(2),td:nth-child(3){font-variant-numeric:tabular-nums}summary{cursor:pointer;color:#175995}
@media(max-width:540px){.pair{grid-template-columns:1fr}body{font-size:15px}h2{font-size:19px}}
</style><main><small>ASAP7 · npu_flash_end · R4 시험본</small><h1>플래시 배선과 남은 타이밍 문제</h1>
<section><h2>M5 끝 간격이 20 nm에서 84 nm로 늘었습니다</h2>
<p>데이터 신호 90번의 M6 배선과 비아 두 개를 위로 64 nm 옮겨 91번 신호와의 간격을 확보했습니다. 두 규칙의 최소 간격은 40 nm입니다.</p>
<div class="pair">DIAGRAMS</div>
<aside>DEF와 기술 파일에서 두 신호의 도형만 뽑아 같은 비율로 표시했습니다. 파랑은 90번, 초록은 91번입니다. 진한 세로선은 M5, 옅은 가로선은 M6, 남색 사각형은 비아입니다. 가운데 가는 선은 두 배선 끝의 세로 간격입니다.</aside>
<p>채널 안의 플래시 하단과 북쪽 경계 44구역에서 기존 표식 2건이 사라졌고 2,686건이 남았습니다. 새 표식은 없었습니다. 전체 칩의 규칙 검사와 전압 강하 검증은 남아 있습니다.</p></section>
<section><h2>느린 코너에서 남은 문제</h2>
<p>1 GHz에서 가장 느린 셋업 경로는 링크 호스트 u_link/xs[37]에서 클록 게이트 _14340_/ENA까지입니다. 도착 시간은 2,637.9 ps이고 요구 시간은 2,209.7 ps여서 428.1 ps가 부족합니다.</p>
<p>전이시간 위반 2,336건 중 2,334건은 배선망 1,561개에 해당합니다. 나머지 2건은 RTL에서 연결하지 않은 u_link/r_resp[0]과 [1] 출력입니다. 이번에 조사한 데이터 신호 89~91번은 세 망 모두 전이시간 위반이 없습니다.</p></section>
<section><h2>전이시간 위반이 있는 배선망</h2>
<p>한도는 320 ps입니다. 망 이름을 누르면 연결된 핀이 표시됩니다. 최대 전이시간이 긴 순서로 정렬했습니다.</p>
<div class="filters"><input type="search" id="find" placeholder="망 또는 핀 검색" aria-label="망 또는 핀 검색">
<select id="limit" aria-label="표식 수"><option value="1">전체 배선망</option><option value="2">표식 2건 이상</option><option value="3">표식 3건 이상</option></select></div><output aria-live="polite"></output>
<div class="scroll"><table><thead><tr><th>망 이름과 연결 핀</th><th>표식 수</th><th>최대 ps</th><th>가장 느린 핀</th></tr></thead><tbody>NETDATA</tbody></table></div>
<aside>모든 값은 OpenSTA가 표시한 정밀도 기준입니다. 같은 망에서 여러 핀이 기준을 넘을 수 있습니다.</aside></section></main>
<script>
const field=document.querySelector('#find'),limit=document.querySelector('#limit'),summary=document.querySelector('output');
const data=Array.from(document.querySelectorAll('tbody tr'),r=>[r,r.textContent.toLowerCase(),Number(r.dataset.n)]);
function render(){
 const term=field.value.toLowerCase().trim();let found=0,marks=0;
 for(const [row,text,n] of data){
  row.hidden=n<Number(limit.value)||!text.includes(term);
  if(!row.hidden){found++;marks+=n}
 }
 summary.textContent='배선망 '+found.toLocaleString('ko-KR')+'개 · 표식 '+marks.toLocaleString('ko-KR')+'건'
}
field.addEventListener('input',render);limit.addEventListener('change',render);render()
</script></html>"""
    (out/'NPU-Flash-R4-KO.html').write_text(doc.replace('DIAGRAMS',diagrams).replace('NETDATA',table))
if __name__=='__main__':build(*map(Path,sys.argv[1:]))

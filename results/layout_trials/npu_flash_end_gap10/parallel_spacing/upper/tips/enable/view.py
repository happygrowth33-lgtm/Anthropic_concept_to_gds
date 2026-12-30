"""Korean review of the measured sites. All plotted rectangles come from GDS."""
from pathlib import Path
from html import escape
import json
import sys
import csv
from center import sites
from verify_local import read, verify

here=Path(__file__).resolve().parent
data=here/'measured'
if not __debug__:
    raise RuntimeError("Assertions required")


def show(site,mode):
    cell,net,x,y,u = site
    geo=read(mode+'.metal.json')['windows'][1]
    after=mode=='centered'
    tx=x-9 if after else x
    width,height=244,164
    left,bottom=x-width//2,y-height//2
    svg=[f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{cell} {mode}">']
    for layer in ['M1','M2','V1']:
        for a,b,c,d in geo[layer]['rectangles']:
            if a>=4*(left+width) or b>=4*(bottom+height) or c<=4*left or d<=4*bottom:
                continue
            center=(a+c,b+d)==(8*tx,8*y)
            special=' chosen' if layer=='V1' and center else ''
            svg.append(f'<rect class="{layer}{special}" x="{a/4-left:g}" y="{height-d/4+bottom:g}" width="{(c-a)/4:g}" height="{(d-b)/4:g}"/>')
    if not after:
        mark = next(t for t in read('results.json')['removed'] if abs(t[2][0]/4-x)<30)
        a,b,c,d=[z/4 for z in mark[2]]
        svg.append(f'<rect class="mr" x="{a-left-2}" y="{height-d+bottom-2}" width="{c-a+4}" height="{d-b+4}"/>')
    svg.append('<rect x="6" y="141" width="71" height="19" rx="3" fill="#0c2235"/><path d="M11 148 h50" stroke="#fff" stroke-width="1.2"/><text font-size="7" fill="white" x="11" y="157">50 nm</text></svg>')
    title='이동 후' if after else '이동 전'
    assert sum('chosen' in item for item in svg)==1
    return f'<figure><figcaption><b>{title}</b> <span>x = {tx/1000:.3f} µm</span></figcaption>'+''.join(svg)+'</figure>'


def generate():
    local=verify()
    assert local==read('results.json')
    timing=read('../summary.json')['corners']
    slow=timing['SS']
    assert not slow['closed'] and not slow['new_negative']
    assert len(slow['same_launch_changes'])==45 and len(slow['changed_launch'])==2
    assert all(k['delta']>0 for k in slow['same_launch_changes'].values())
    assert not sum(v['pair_differences'] for v in timing.values())
    cases=[]
    for p in sites:
        cell,net,x,y,u=p
        cases.append(f'<article><h3>{cell} <small>OR3x1 · {net} · y = {y/1000:.3f} µm</small></h3><div class="pair">'+show(p,'e4')+show(p,'centered')+'</div></article>')
    rows=[]
    for co in ('SS','TT','FF'):
        before,after=(timing[co][k] for k in ('before','after'))
        def val(d,m):return d['worst'][m]['slack_ps']
        values=[val(before,'max'),val(after,'max'),val(after,'min'),after['metrics']['setup_in_ps'],after['metrics']['hold_in_ps']]
        cells=''.join(f'<td class="{"bad" if z<0 else "good"}">{z:+.3f}</td>' for z in values)
        rows.append(f"<tr><th>{co}</th>{cells}<td>{after['metrics']['negative_max']}</td><td>{int(after['metrics']['slew_violations']):,}</td></tr>")
    with (data/'stages.csv').open(encoding='utf-8-sig') as f:
        stages=list(csv.reader(f))[1:]
    assert len(stages)==11
    stage_rows=[]
    for v in stages:
        if v[0]=='_14340_/ENA' or v[0].endswith('/Y') or v[0].startswith('u_link'):
            title=v[1].split('_ASAP')[0]+((' → '+v[2].split('_ASAP')[0]) if v[2]!=v[1] else '')
            stage_rows.append('<tr><th>'+escape(v[0])+'</th><td>'+title+'</td>'+''.join(f'<td>{float(k):.3f}</td>' for k in v[5:9])+'</tr>')
    return (here/'page.html').read_text().replace('{{SITES}}',''.join(cases)).replace('{{ROWS}}',''.join(rows)).replace('{{PATH}}',''.join(stage_rows))


if __name__=='__main__':
    page=generate()
    assert page.count('<svg ')==4 and page.count('class="V1 chosen"')==4 and page.count('class="mr"')==2
    assert '{{' not in page and page.count('M1.S.2')>=1
    Path(sys.argv[1]).write_text(page)

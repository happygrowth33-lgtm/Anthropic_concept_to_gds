"""Compare the original and re-opened channel geometry. Coordinates in nm, equal scale."""
from pathlib import Path
import json,sys
import xml.etree.ElementTree as et
from cluster import data,stats,graph,sha,get_nets


def draw(name,first,last,reference,rectangles):
    paths=[]
    coords=[]
    for body,metric in [(first,'original'),(last,'modified')]:
        pieces=data(body)
        assert stats(pieces)==reference[metric]
        assert [list(p) for p in graph(pieces)]==reference['terminals']
        edges=[tuple(map(int,(x,y,a,b))) for layer,x,y,op,a,b,*_ in pieces.elements() if op=='wire']
        assert sum(abs(x-a)+abs(y-b) for x,y,a,b in edges)==reference[metric]['total_nm']
        paths.append(edges)
        for x,y,a,b in edges:
            coords.extend([(x,y),(a,b)])
    xx,yy=zip(*coords)
    low,high=min(yy)-5000,max(yy)+5000
    scale=900/(high-low)
    left,right=min(xx)-5000,max(xx)+5000
    if (right-left)*scale<112:
        delta=(112/scale-(right-left))/2
        left,right=left-delta,right+delta
    px=lambda y:12+(y-low)*scale
    py=lambda x:12+(x-left)*scale
    h=py(right)+46
    lines=[f'<svg role="img" aria-label="{name} 기존 배선과 단축 배선" viewBox="0 0 924 {h:.1f}" style="width:100%;display:block;border-radius:10px;background:#0e2536">']
    for x,y,a,b in rectangles:
        x,y,a,b=max(x,left),max(y,low),min(a,right),min(b,high)
        if a<=x or b<=y:continue
        lines.append(f'<rect x="{px(y):.2f}" y="{py(x):.2f}" width="{px(b)-px(y):.2f}" height="{py(a)-py(x):.2f}" fill="#244459" stroke="#4b6b80" stroke-width="0.7"/>')
    for path,color,width in zip(paths,['#ffad74','#57e3d2'],[3.7,2.9]):
        d=' '.join(f'M{px(y):.2f} {py(x):.2f}L{px(b):.2f} {py(a):.2f}' for x,y,a,b in path)
        lines.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>')
    for _,x,y in reference['terminals']:
        lines.append(f'<circle cx="{px(y):.2f}" cy="{py(x):.2f}" r="5" stroke="#0e2536" stroke-width="1.5" fill="white"/>')
    span=25000*scale
    lines.append(f'<path d="M18 {h-14:.2f}h{span:.2f}m0 -4v8m-{span:.2f} -8v8" stroke="white" stroke-width="1.3"/>')
    lines.append(f'<text x="{18+span/2:.1f}" y="{h-22:.2f}" fill="white" text-anchor="middle" font-size="14">25 µm</text></svg>')
    svg=''.join(lines)
    parsed=et.fromstring(svg)
    assert len(parsed.findall('circle'))==2 and len(parsed.findall('path'))==3
    return svg


def run(fix,src,plan,dest,tag='ch12'):
    sets=json.loads((fix/'fast/measured'/(str(tag)+'-geometry.json')).read_text())['nets']
    old=get_nets(src,sets)
    boxes=[r['rect_nm'] for r in json.loads((fix/'stream/measured/geometry.json').read_text())['ram_boxes']]
    for name,ref in sets.items():
        p=plan/(name+'.route')
        assert sha(p)==ref['route_sha256']
        svg=draw(name,old[name],p.read_text(),ref,boxes)
        (dest/(name+'.svg')).write_text(svg)
    print('PLOTS',len(sets))


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))

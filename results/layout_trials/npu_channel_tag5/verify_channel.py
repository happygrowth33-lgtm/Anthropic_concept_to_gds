"""Check the NPU channel DEF against independent input terminal coordinates in nm.

This checks the two-macro signal seam. It is a continuity and spacing screen
for straight M5/M7 paths and M7 jogs with optional M5 bridges, not an ASAP7 signoff deck.
"""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

WIDTH = {'M5':24, 'V5':24, 'M6':32, 'M7':32, 'V6':32}
LOW, HIGH = 6596160, 6598848


def unescape(name):
    return name.replace('\\[', '[').replace('\\]', ']')


def get_coords(path, dy):
    pins = {}
    for row in path.read_text().splitlines():
        if not row.startswith('PORT '):
            continue
        _, name, direction, layer, *rect = row.split()
        x0,y0,x1,y1 = map(int,rect)
        assert name not in pins
        pins[name] = (direction, layer, (x0+x1)//2, dy+(y0+y1)//2)
    return pins


def parse_route(net, statement):
    m = re.fullmatch(r'\s*(M[57])\s+(.*)',statement.strip(),re.S)
    if not m:
        raise ValueError((net,statement))
    layer, body = m.groups()
    tokens = re.findall(r'\(\s*(\d+|\*)\s+(\d+|\*)\s*\)|(VIA(?:56|67))', body)
    residual = re.sub(r'\(\s*(\d+|\*)\s+(\d+|\*)\s*\)|VIA(?:56|67)|\s+','',body)
    assert not residual, (net,residual)
    x,y = None,None
    vertices = []
    for xx,yy,via in tokens:
        if via:
            assert x is not None
            layer = {'VIA56':{'M5':'M6','M6':'M5'}, 'VIA67':{'M6':'M7','M7':'M6'}}[via][layer]
        else:
            x = x if xx=='*' else int(xx)
            y = y if yy=='*' else int(yy)
        assert x is not None and y is not None
        vertices.append((layer,x,y))
    return vertices


def rect(owner,x0,y0,x1,y1,sx,sy):
    return (min(x0,x1)-sx,min(y0,y1)-sy,max(x0,x1)+sx,max(y0,y1)+sy,owner)


def screen(layer, shapes):
    active=[]
    minimum={'V6':45,'V5':33}.get(layer,WIDTH[layer])
    touches, close = set(),set()
    for x0,y0,x1,y1,name in sorted(shapes):
        active=[r for r in active if r[2]+minimum > x0]
        for a,b,c,d,other in active:
            if other==name and layer not in ('V5','V6'):
                continue
            dx=max(x0-c,a-x1,0)
            dy=max(y0-d,b-y1,0)
            if dx==0 and dy==0:
                touches.add(tuple(sorted([name,other])))
            elif dx*dx+dy*dy < minimum*minimum:
                close.add(tuple(sorted([name,other])))
        active.append((x0,y0,x1,y1,name))
    return {'rectangles':len(shapes),'threshold_nm':minimum,
            'contacts':len(touches),'below_simple_spacing':len(close),
            'examples':[list(p) for p in sorted(touches|close)[:5]]}


def read_ports(raw):
    section=re.search(r'^PINS\s+(\d+)\s*;(.*?)^END PINS',raw,re.M|re.S)
    parts=[part.strip() for part in section[2].split(';') if part.strip()]
    assert len(parts)==int(section[1])
    ports={}
    supplies=set()
    for part in parts:
        name=unescape(part.split()[1])
        if '+ USE POWER' in part or '+ USE GROUND' in part:
            assert name in ('VDD','VSS')
            supplies.add(name)
            continue
        direction=re.search(r'\+ DIRECTION (INPUT|OUTPUT)\b',part)[1]
        net=unescape(re.search(r'\+ NET (\S+)',part)[1])
        m=re.search(r'\+ LAYER (M\d+) \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)\s*\+ FIXED \( (\d+) (\d+) \) N$', part)
        assert m and part.count('+ LAYER ')==1 and name not in ports, part
        a,b,c,d,x,y=map(int,m.groups()[1:])
        assert a==-c and b==-d
        ports[name]=(net,direction,m[1],x,y)
    assert supplies in (set(),{'VDD','VSS'})
    return ports


def verify(folder, geometry=None):
    strip=get_coords(folder/'npu_strip.txt',0)
    flash=get_coords(folder/'npu_flash_end.txt',HIGH)
    assert len(strip)==12032 and len(flash)==6593
    raw=(folder/'npu_channel_trial.def').read_text()
    assert 'UNITS DISTANCE MICRONS 1000 ;' in raw
    section = re.search(r'^NETS\s+(\d+)\s*;(.*?)^END NETS',raw,re.M|re.S)
    assert section
    parts = [s.strip() for s in section[2].split(';') if s.strip()]
    assert len(parts)==int(section[1])
    ports=read_ports(raw)
    with (folder/'pairs.tsv').open() as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    pairs={unescape(row['net']): row for row in rows}
    assert len(rows)==len(pairs)==2230
    seen, extra, unused = set(), set(), set()
    mapped={k:set() for k in ('u_strip','u_flash')}
    shapes=defaultdict(list)
    kinds=Counter()
    tracks=set()
    total_len=Counter()
    for part in parts:
        header, sep, routing = part.partition('+ ROUTED')
        net=unescape(header.split()[1])
        refs=[(instance,unescape(pin)) for instance,pin in re.findall(r'\(\s*(\S+)\s+(\S+)\s*\)',header)]
        assert len(refs)==len(dict(refs))
        terminals=dict(refs)
        for inst,pin in refs:
            if inst=='PIN':
                continue
            assert inst in mapped and pin not in mapped[inst]
            mapped[inst].add(pin)
        if 'PIN' in terminals:
            assert len(terminals)==2 and not sep
            name=terminals['PIN']
            assert name not in extra
            inst,pin=next((it,pin) for it,pin in refs if it!='PIN')
            geom=(strip if inst=='u_strip' else flash)[pin]
            assert ports[name]==(net,*geom),(name,ports[name],geom)
            extra.add(name)
            continue
        if len(refs)==1:
            inst,pin=refs[0]
            assert not sep and (strip if inst=='u_strip' else flash)[pin][0]=='OUTPUT'
            unused.add((inst,pin))
            continue
        assert set(terminals)=={'u_strip','u_flash'} and sep and net not in seen
        seen.add(net)
        bottom, top = strip[terminals['u_strip']], flash[terminals['u_flash']]
        assert bottom[0]!=top[0] and bottom[3]<=LOW<HIGH<=top[3]
        row=pairs[net]
        assert terminals=={'u_strip':row['from'],'u_flash':row['to']}
        for prefix,pin in [('low',bottom),('high',top)]:
            assert pin[1:]==(row[prefix+'_layer'],int(row[prefix+'_x']),int(row[prefix+'_y']))
        vs=parse_route(net,routing)
        if vs[0]==top[1:]:
            vs.reverse()
        assert vs[0]==bottom[1:] and vs[-1]==top[1:], (net,bottom,top,vs)
        layers=[pt[0] for pt in vs]
        if len(vs)==2:
            assert layers[0]==layers[1] and layers[0] in ('M5','M7')
            kinds['straight_'+layers[0]]+=1
        else:
            order=layers[::2]
            assert order in (['M7','M6','M7'],['M7','M6','M5','M6','M7']), (net,layers)
            assert order==layers[1::2]
            if len(order)==5:
                assert vs[4][1]%48==12 and vs[5][2]-vs[4][2]>=128
            for l,x,y in vs:
                if l=='M6':
                    assert LOW < y < HIGH and y%64==16
                    tracks.add(y)
            kinds['_'.join(order)]+=1
        for (l,x,y),(k,u,v) in zip(vs,vs[1:]):
            if l==k:
                assert (y==v and x!=u) if l=='M6' else (x==u and y<v)
                half=WIDTH[l]//2
                shapes[l].append(rect(net,x,y,u,v,half,half))
                total_len[l]+=abs(x-u)+abs(y-v)
            else:
                assert x==u and y==v and 'M6' in (l,k)
                enclosures=([('M6',27,16),('M7',16,27),('V6',16,16)] if 'M7' in (l,k)
                            else [('M5',12,27),('M6',23,16),('V5',12,16)])
                for layer,sx,sy in enclosures:
                    shapes[layer].append(rect(net,x,y,x,y,sx,sy))
    # The RTL leaves the downlink unused and connects dm[39:0] to lc.
    # Yosys omits empty port associations from the DEF altogether. The high
    # bits of the connected 328-bit bus remain as single-output nets.
    omitted = {'dl_v_o'} | {f'dl_d_o[{i}]' for i in range(2048)}
    assert strip.keys()-mapped['u_strip']==omitted
    assert all(strip[name][0]=='OUTPUT' for name in omitted)
    assert mapped['u_flash']==flash.keys()
    assert unused=={('u_strip',f'dm_o[{i}]') for i in range(40,328)}
    assert extra==ports.keys() and len(extra)==11828
    assert len(extra)+len(unused)+len(omitted)+2*len(seen)==len(strip)+len(flash)
    assert seen==pairs.keys() and len(seen)==2230
    result=dict(signal_only=True, gap_nm=HIGH-LOW, internal_nets=len(seen), external_ports=len(extra),
                single_output_nets=len(unused), omitted_output_pins=len(omitted), paths=dict(kinds), jog_track_y_nm=sorted(tracks),
                wire_length_nm=dict(total_len), screen={l:screen(l,s) for l,s in sorted(shapes.items())})
    if geometry is not None:
        geometry.update(shapes)
    (folder/'check.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    opts=parser.parse_args()
    print(verify(opts.folder))

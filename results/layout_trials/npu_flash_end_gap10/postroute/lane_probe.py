"""Join every data-path stage on R2 wr_o[128] to its routed DEF net."""
import re,json,csv,sys,hashlib,gzip
from pathlib import Path
from collections import Counter

folder=Path(__file__).parent
def sha(f):
    with f.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def report(logdir,accepted,dest):
    for index in ['lane.ok','lane.inputs']:
        for line in (logdir/index).read_text().splitlines():
            key,f=line.split('  ',1)
            assert sha(Path(f))==key
    log=logdir/'lane.log'
    text=log.read_text()
    assert 'finished 0 peak' in text and 'LANE_PROBE_DONE' in text and '[ERROR' not in text
    reference=accepted/'signoff_TT.txt'
    base=accepted/'results/asap7/npu_rd_lane/base'
    signals=re.findall(r'^SIGNOFF .*$',text,re.M)
    assert len(signals)>=9 and signals==re.findall(r'^SIGNOFF .*$',reference.read_text(),re.M)[:len(signals)]
    capture={}
    for load,mode,launch,segment in re.findall(r'^TARGET (\S+) (max|min) (\S+)\n(.*?)(?=^TARGET|^LANE_PROBE_DONE)',text,re.M|re.S):
        assert launch=='u_wr.d_o[128]$_DFFE_PP_/QN'
        capture[load,mode]=segment
    times={f'{k[0]}_{k[1]}':float(re.search(r'([\d.]+) [v^] wr_o\[128\] \(out\)',s)[1]) for k,s in capture.items()}
    assert len(times)==6
    target=capture['20.7','max']
    clk=float(re.search(r'([\d.]+) \^ u_wr\.d_o\[128\]\$_DFFE_PP_/CLK ',target)[1])
    rows=re.findall(r'([\d.]+)\s+([\d.]+) [v^] (\S+) \((\S+)\)',target.split('u_wr.d_o[128]$_DFFE_PP_/CLK')[1].split('data arrival time')[0])
    assert rows[0][2]==launch and rows[-1][2]=='wr_o[128]'
    nets=['_06179_','net2054','net13775','net18464','net18463','net21668','net13774','pb_n253','net25178','wr_o[128]']
    assert len(rows)==len(nets)+1
    f=base/'6_final.def'
    sections={}
    net=None
    with f.open() as stream:
        for line in stream:
            if line.startswith('UNITS DISTANCE MICRONS'):assert line.split()[3]=='1000'
            if line.startswith('NETS '):break
        for line in stream:
            if line.startswith('END NETS'):break
            if line.startswith('    - '):
                net=line.split()[1]
                if net in nets:sections[net]=[line.replace('\\','')]
            elif net in nets:sections[net].append(line)
    assert set(sections)==set(nets)
    result=[]
    for n,src,tgt in zip(nets,rows,rows[1:]):
        defp=sections[n]
        assert '( '+src[2].replace('/',' ')+' )' in defp[0],defp[0]
        sink='PIN wr_o[128]' if tgt[2]=='wr_o[128]' else tgt[2].split('/')[0]+' A'
        assert '( '+sink+' )' in defp[0],defp[0]
        layers=Counter()
        vias=0
        patches=0
        for l in defp[1:]:
            m=re.search(r'(?:ROUTED|NEW) (M\d+) \( (\d+) (\d+)(?: \d+)? \) (.*)',l)
            if not m:
                assert not l.strip().strip(';'),l
                continue
            layer,x,y,rem=m.groups()
            if re.fullmatch(r'RECT \( -?\d+ -?\d+ -?\d+ -?\d+ \)\s*;?',rem):
                patches+=1
                continue
            if rem.startswith('VIA'):
                vias+=1
                continue
            m2=re.fullmatch(r'\( ([\d*]+) ([\d*]+)(?: \d+)? \)\s*;?',rem)
            assert m2,rem
            xx,yy=m2.groups()
            assert xx=='*' or yy=='*'
            length=abs(int(yy)-int(y)) if xx=='*' else abs(int(xx)-int(x))
            layers[layer]+=length
        result.append(dict(net=n,source=src[2],through=tgt[2],delay_ps=float(tgt[0]),arrival_ps=float(tgt[1]),
                           length_um=sum(layers.values())/1000,layer_nm=dict(layers),vias=vias,patches=patches))
    assert abs(clk+float(rows[0][0])+sum(d['delay_ps'] for d in result)-times['20.7_max'])<.01
    summary=dict(scope='R2 TT extracted SPEF with 20.7 fF lumped load. Each increment includes the incoming wire and the receiving cell. The child clock origin is zero.',
      launch_clk_ps=clk,launch_QN_ps=float(rows[0][1]),load_sweep_ps=times,path=result,
      hashes={file.name:sha(file) for file in [log,f,base/'6_final.odb',base/'6_final.spef',reference,folder/'lane_probe.tcl']})
    (folder/'lane_probe.json').write_text(json.dumps(summary,indent=2)+'\n')
    (folder/'lane_probe.log.gz').write_bytes(gzip.compress(log.read_bytes(),mtime=0))
    with dest.open('w',encoding='utf-8-sig',newline='') as fh:
        wr=csv.writer(fh)
        wr.writerow(['R2 TT 20.7 fF 신호망','시작 핀','도착 셀 출력 또는 단자','배선과 다음 셀 합산 지연 (ps)','누적 도착 시간 (ps)','배선 길이 (µm)','비아 수','보강 사각형 수']+[f'M{i} 길이 (µm)' for i in range(1,10)])
        for rec in result:
            wr.writerow([rec[k] for k in ('net','source','through','delay_ps','arrival_ps','length_um','vias','patches')]+[rec['layer_nm'].get(f'M{i}',0)/1000 for i in range(1,10)])
    print('timing and physical path',len(result),clk,times)
    print('longest stages',[(r['net'],r['length_um'],r['delay_ps'],r['vias']) for r in sorted(result,key=lambda d:-d['delay_ps'])[:4]])
if __name__=='__main__':report(*map(Path,sys.argv[1:]))

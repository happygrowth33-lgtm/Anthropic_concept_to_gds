"""Cross-check the persistent clock marker against the two-bank DEF and fixed power grid."""
from pathlib import Path
import csv,gzip,hashlib,json,re,subprocess,sys
from east_detail import coord,out,atomic
net='clknet_1_1_0_clk_regs'
bbox=[173538,32412,173622,32448]
def sha(f):
    with f.open('rb') as src:return hashlib.file_digest(src,'sha256').hexdigest()
def verify(folder):
    for item in ['inputs','complete']:
        for row in (folder/item).read_text().splitlines():
            key,p=row.split('  ')
            assert sha(Path(p))==key,p

def check(gt,rule,csv_dest):
    verify(gt)
    verify(rule)
    log=(gt/'read.log').read_text()
    assert 'PAIR_OK 10058 24 2' in log and 'PAIR_GAP_DONE' in log and 'finished 0 peak' in log
    for rail in ['VSS','VDD']:assert f'All shapes on net {rail} are connected.' in log
    shape=(gt/'gap.tsv').read_text().splitlines()
    assert shape[0]=='MARKER M4 '+' '.join(map(str,bbox))
    terminals=[line.split()[1:3] for line in shape if line.startswith('CLOCK ')]
    assert len(terminals)==5 and sum(pin=='Y' for name,pin in terminals)==1
    rails=[list(map(int,x.split()[3:])) for x in shape if x.startswith('RAIL VSS M4 ')]
    x0,y0,x1,y1=bbox
    supply,=[r for r in rails if r[0]==x0 and r[2:]==[x1,y0]]
    design=subprocess.check_output(['zstd','-qdc',rule/'grt.def.zst'])
    digest=hashlib.sha256(design).hexdigest()
    assert digest==(rule/'def.sha').read_text().split()[0]
    text=design.decode()
    assert 'DESIGN npu_hbm_end ;' in text and 'UNITS DISTANCE MICRONS 1000 ;' in text
    record,=re.findall(r'^    - '+re.escape(net)+r' .+$',text,re.M)
    name=re.search(r'\+ USE CLOCK \+ NONDEFAULTRULE (\w+) ;',record)[1]
    assert sorted([list(x) for x in re.findall(r'\( (\S+) (\w+) \)',record)])==sorted(terminals)
    ndr=text.split('NONDEFAULTRULES 1 ;\n')[1].split('END NONDEFAULTRULES')[0]
    assert ndr.lstrip().startswith('- '+name+'\n')
    width,required=map(int,re.search(r'LAYER M4 WIDTH (\d+) SPACING (\d+)',ndr).groups())
    track,=re.findall(r'^TRACKS Y \d+ DO \d+ STEP \d+ LAYER M4 ;$',text,re.M)
    ybase,ny,pitch=map(int,re.findall(r'\d+',track)[:3])
    yclock=y1+width//2
    assert ybase<yclock<ybase+ny*pitch and (yclock-ybase)%pitch==0
    assert (width,required,pitch,y1-y0)==(24,48,48,36)
    turns=[]
    for entry in json.loads((out/'comparison.json').read_text())['pair']:
        turn=entry['pass_number']
        if turn<26:continue
        raw=gzip.decompress((out/f'5_route_drc.rpt-{turn-1}.rpt.gz').read_bytes())
        assert hashlib.sha256(raw).hexdigest()==entry['source_sha256']
        for part in raw.decode().split('violation type: ')[1:]:
            *vals,layer=coord.search(part).groups()
            if layer!='M4' or [round(1000*float(v)) for v in vals]!=bbox:continue
            assert part.startswith('Metal Spacing\n') and set(re.findall(r'net:(\S+)',part))=={'VSS',net}
            turns.append(turn)
    assert turns[:5]==[26,31,36,41,46]
    result=dict(scope='GRT fixed metal and NDR cross-checked against saved DRT markers. No wire moved. Candidate track occupancy needs the completed detailed DEF.',
        design='npu_hbm_end',grt_def_sha256=digest,clock=net,rule=name,terminals=terminals,
        wire_width_nm=width,spacing_nm=required,marker_nm=bbox,observed_nm=y1-y0,deficit_nm=required-(y1-y0),
        supply_nm=supply,snapshots=turns,pitch_nm=pitch,inferred_center_nm=yclock,
        candidate_center_nm=yclock+pitch,estimated_gap_nm=y1-y0+pitch,
        placement_checked=True,power_connected=True,approved=False)
    atomic(out/'clock_gap.json',(json.dumps(result,indent=2)+'\n').encode())
    atomic(out/'clock_rule.def.txt',(track+'\n'+ndr+record+'\n').encode())
    atomic(out/'supply.tsv',(gt/'gap.tsv').read_bytes())
    atomic(out/'gap_check.log.gz',gzip.compress(log.encode(),mtime=0))
    with csv_dest.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['좌표 보고 차수','층','접지선','클록선','규칙','배선 폭 (nm)','필요 간격 (nm)','보고된 간격 (nm)','부족 (nm)','최소 X (nm)','최소 Y (nm)','최대 X (nm)','최대 Y (nm)'])
        for k in turns:w.writerow([k,'M4','VSS',net,name,width,required,y1-y0,required-(y1-y0),*bbox])
    print('HBM_GAP',turns,net,name,width,required,y1-y0,required-(y1-y0))

if __name__=='__main__':check(*map(Path,sys.argv[1:]))

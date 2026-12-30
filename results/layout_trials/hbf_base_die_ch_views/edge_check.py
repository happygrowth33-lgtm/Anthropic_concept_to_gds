"""Compare the worst paths at identical CTS placement in two independent STA sessions."""
from pathlib import Path
import re, json, sys

def parse(path, block, variant, sdc=None):
    s=path.read_text()
    assert s.endswith('EDGE_DONE '+block+' '+variant+'\n')
    evidence=re.findall('^EDGE_INPUT '+block+' '+variant+r' (\d+) 1024 (-to|-from)$',s,re.M)
    assert len(evidence)==1
    cells,direct=evidence[0]
    if block=='hbf_rd_core':assert 'EDGE_RC long_wires_rc' in s
    assert direct==('-to' if block=='hbf_dat' else '-from')
    data={}
    for scope in ('block','bus'):
        for kind,check in [('max','setup'),('min','hold')]:
            report=s.split('EDGE '+scope+' '+kind+'\n')[1].split('EDGE')[0]
            paths=[]
            for record in report.split('Startpoint: ')[1:]:
                point=record.split()[0]
                end=record.split('Endpoint: ')[1].split()[0]
                tag=record.split('Path Group: ')[1].split()[0]
                slack=float(re.search(r'(-?\d+\.\d+)\s+slack \(',record)[1])
                if scope=='bus':
                    bus=end if direct=='-to' else point
                    assert re.fullmatch(r'fw_data\[\d+\]',bus)
                paths.append(dict(slack_ps=slack,source=point,sink=end,group=tag))
            if not paths and (block,scope,kind)==('hbf_rd_core','bus','min'):
                # The frozen reader SDC excludes input hold. Do not report a zero slack.
                assert report.strip()=='No paths found.' and sdc is not None
                constraints=' '.join(sdc.read_text().replace(chr(92)+chr(10),' ').split())
                assert 'set_false_path -hold -from [all_inputs -no_clocks]' in constraints
                data['bus_hold']=dict(slack_ps=None,reason='Input hold excluded by the frozen 4_cts.sdc')
                continue
            assert paths
            # Include IO and asynchronous groups in the worst-case number across the full block.
            data[scope+'_'+check]=min(paths,key=lambda r:r['slack_ps'])
    return cells,data

def compare(root,block,sdc=None):
    before,left=parse(root/f'edge-{block}-before.log',block,'before',sdc)
    after,right=parse(root/f'edge-{block}-guarded.log',block,'guarded',sdc)
    assert before==after and left.keys()==right.keys()
    assert all((v["slack_ps"] is None)==(right[k]["slack_ps"] is None) for k,v in left.items())
    result=dict(block=block,instances=int(before),bus_bits=1024,
       scope='TT, same 4_cts.sdc and placed cells, estimated RC. No fresh routing, extraction or signoff.',
       before=left,guarded=right,
       change_ps={k:(None if v['slack_ps'] is None else round(right[k]['slack_ps']-v['slack_ps'],4)) for k,v in left.items()})
    (root/('edge-'+block+'.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(block,'delta ps',result['change_ps'])
    return result
if __name__=='__main__':
    compare(Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3]) if len(sys.argv)>3 else None)

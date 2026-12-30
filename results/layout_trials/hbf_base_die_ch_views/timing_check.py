"""Verify the two-port timing harness against the parent, including a capacitance sensitivity."""
from pathlib import Path
import csv, json, re, hashlib, sys

def main(folder):
    with (folder/'compare-placed'/'pairs.csv').open() as fp:
        target={r['net']:r for r in csv.DictReader(fp) if r['net'] in ('u_channel.own','u_channel.tb_ready')}
    assert len(target)==2
    for n,row in target.items():
        assert row['first']=='hbf_blk' and row['second']=='hbf_boot'
        assert row['first_pin']==row['second_pin']==n.split('.')[-1]
        assert row['same_track']=='1' and row['updated_nm']=='8724'
    parent=(folder/'parent/reports/asap7/hbf_base_die_ch/base/2_floorplan_final.rpt').read_text()
    paths=[p.split('slack (',1)[0] for p in parent.split('Startpoint: ')[1:] if p.startswith('u_channel.u_boot ') and 'slack (' in p]
    worst=min(float(p.split()[-1]) for p in paths if 'u_channel.u_blk/tb_ready' in p and 'u_channel.u_boot/own' in p)
    result=dict(clock_period_ps=1000,scope='hbf_boot.own through hbf_blk.tb_ready to hbf_boot only. Ideal same clock. Original Liberty timing. No full-channel signoff.',
                pin_distance_nm_per_net=8724,estimated_cap_per_net_fF=1.48308,
                model='Original 0.17 fF/um applied to pin distance, lumped. No resistance, detours or coupling.',
                parent_initial_slack_ps=worst,corner={})
    for corner in ('TT','SS','FF'):
        log=(folder/'timing'/(corner+'.log')).read_text()
        chunks=log.split('READY '+corner+' ')[1:]
        assert len(chunks)==2 and all('launch/own' in p and 'response/tb_ready' in p and 'launch/tb_ready' in p for p in chunks)
        fields={}
        for key,part in zip(('no_wire','lumped_wire'),chunks):
            slack=float(re.search(r'(-?[\d.]+)\s+slack \(',part)[1])
            fields[key+'_slack_ps']=slack
            assert ('0.0' if key=='no_wire' else '1.48308')==part.splitlines()[0]
        fields['increment_ps']=round(fields['lumped_wire_slack_ps']-fields['no_wire_slack_ps'],4)
        assert fields['increment_ps']<0
        fields['sha256']={}
        for block in ('hbf_boot','hbf_blk'):
            data=Path('gds/views')/block/f'{block}_{corner}.lib.gz'
            fields['sha256'][data.name]=hashlib.sha256(data.read_bytes()).hexdigest()
        result['corner'][corner]=fields
    assert abs(result['corner']['TT']['no_wire_slack_ps']-worst)<0.01
    (folder/'timing'/'ready.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Ready path verified',worst,[row['lumped_wire_slack_ps'] for row in result['corner'].values()])

if __name__=='__main__':
    main(Path(sys.argv[1]))

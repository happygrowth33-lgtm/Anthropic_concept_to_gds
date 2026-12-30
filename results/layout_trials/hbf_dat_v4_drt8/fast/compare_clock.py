"""Identify the common capture leaf in reports and compare the FF clock arrival."""
from collections import Counter
from pathlib import Path
from decimal import Decimal
import re, json, hashlib, sys


def run(fix,source,logs,out):
    row=next(s for s in source.open() if s.startswith('    - clknet_leaf_2_clk (')).replace('\\','')
    ends=re.findall(r'\( (\S+) clk \)',row)
    assert len(ends)==3 and '( clkbuf_leaf_2_clk Y )' in row
    results={}
    for corner in ['FF','TT']:
        pair=[]
        for folder,trial in [('hold','address-check'),('fast','leaf-check')]:
            checkpoint=trial+'-'+corner
            summary=json.loads((fix/folder/'measured'/(checkpoint+'.json')).read_text())
            assert summary['corner']==corner and not summary['approved']
            raw=(logs/(checkpoint+'.log')).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==summary['sha256']['run.log']
            neg=[r for r in summary['example_failing_paths'] if r['delay']=='min' and r['slack_ps']<0]
            pins={r['pin']:r for r in neg}
            counts=Counter(r['endpoint'] for r in pins.values())
            vals=dict(changed=summary['changed_buffers'],negative_pins=len(pins),by_endpoint=counts,
                      hold_reg_ps=summary['metrics']['hold_reg_wns_ps'],setup_reg_ps=summary['metrics']['setup_reg_ps'],
                      log_sha256=summary['sha256']['run.log'])
            assert raw.count(b'SWAP_VERIFIED hold40648 BUFx2_ASAP7_75t_R HB2xp67_ASAP7_75t_R')==1
            edits=re.findall(r'^ADDRESS_EDIT (\w+) ',raw.decode(),re.M)
            assert len(edits)==7
            if not pair:
                assert edits==vals['changed']
                vals['changed']=['hold40648']+edits
                libs=summary['sram_libraries']
                fingerprints=summary['sha256']
            else:
                assert libs==summary['sram_libraries']
                for name in ('signoff.tcl','constraint.sdc','hbf_dat.sdc','busy.tcl','hbf_wr_cores.sdc','measured.spef','changed.odb'):
                    assert fingerprints[name]==summary['sha256'][name]
                assert vals['changed']==pair[0]['changed']+['clkbuf_leaf_2_clk']
            if corner=='FF':
                assert set(counts)<=set(ends)
                sink='u_wr.u_there.m.col[0].u_ram'
                values=re.findall(r'^\s*(\d+\.\d{4}) +(\d+\.\d{4}) +(\d+\.\d{4}) \^ '+re.escape(sink)+r'/clk ',raw.decode(),re.M)
                assert len(set(values))==1
                slew,wire,arrival=map(float,values[0])
                name=sink+'/wdata[28]'
                slack=pins[name]['slack_ps']
                assert min(r['slack_ps'] for r in pins.values())==slack
                vals.update(pin=name,min_slack_ps=slack,clock_slew_ps=slew,clock_arrival_ps=arrival)
            pair.append(vals)
        results[corner]=pair
    old,new=results['FF']
    assert [old['negative_pins'],new['negative_pins']]==[31,97]
    assert new['min_slack_ps']<old['min_slack_ps']
    delta=lambda k:float(Decimal(str(new[k]))-Decimal(str(old[k])))
    verdict=dict(approved=False,adopted=False,shared_clock=ends,results=results,ff_delta_ps={k:delta(k) for k in ['clock_slew_ps','clock_arrival_ps','min_slack_ps']},
                 scope='Existing parasitics. One clock buffer change on top of the address trial. Distinct reported negative internal hold endpoints, not a count of all possible paths. Rejected on both corners.')
    out.write_text(json.dumps(verdict,indent=2)+'\n')
    print(verdict['ff_delta_ps'])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))

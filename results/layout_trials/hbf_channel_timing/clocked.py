"""Compare after the original clock build, without substituting pre-CTS timing."""
from pathlib import Path
import re,json,sys
from report import sta
root=Path(sys.argv[1])
result={'scope':'Propagated CTS clocks and long-wire RC. TT placement estimate, 7 approved and 2 provisional child views.'}
for case in ['timing','branch']:
 path=root/('4_cts-'+case)/'log'
 row=sta(path,'4_cts')
 assert row['setup']['worst_path']['start']=='u_channel.u_blk' and row['setup']['worst_path']['end']=='u_channel.u_boot'
 body=path.read_text().split('Startpoint: u_channel.u_blk ')[1].split('data arrival time')[0]
 delays={}
 for sink in ['u_blk','u_boot']:
  entry,=[line for line in body.splitlines() if 'u_channel.'+sink+'/tb_ready ' in line]
  delays[sink]=float(entry.split()[-5])
 row['tb_ready_delay_ps']={'clk_to_output_model':delays['u_blk'],'interconnect':delays['u_boot']}
 result[case]=row
print('margin',result['timing']['parity']['slack_ps'],result['branch']['parity']['slack_ps'])
p=root/'4_cts-branchcheck'
if (p/'done').exists():
 assert (p/'changes.tsv').read_bytes()==(root/'4_cts-branch/changes.tsv').read_bytes()
 text=(p/'log').read_text()
 assert 'PLACEMENT_CHECK 0\n' in text and 'CHECK_DONE 4_cts' in text
 assert 'SUPPLY after unbound_pins=0 affected_cells=0 checked_pins=145980' in text
 result['branch']['check']={'placement_errors':0,'supply_pins_checked':145980,'unbound_after_global_connect':0}
 assert (root/'4_cts-branch/changes.tsv').read_text().count('\n')==12
Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
print(result['timing']['tb_ready_delay_ps'])

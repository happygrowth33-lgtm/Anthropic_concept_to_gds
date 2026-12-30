"""Run one read-only pre-route assessment. The RC source and label differ from signoff.

From the project root: python3 results/layout_trials/global_corner/probe.py ROOTFS LAY_HOME RUN CORNER WORK
The selected ORFS job must have a complete, saved global routing checkpoint.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess

def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def tcl(block):
    prefix=Path('flow/signoff.tcl').read_text().split('# Edges at our output pins')[0]
    start=prefix.index('if { $node eq "asap7" || [file exists $base.spef] }')
    end=prefix.index('say check_ps',start)
    prefix=prefix[:start]+'source $plat/setRC.tcl\nestimate_parasitics -global_routing\n'+prefix[end:]
    assert prefix.count('read_db $base.odb')==1
    prefix=prefix.replace('read_db $base.odb','read_db /tmp/input/5_1_grt.odb')
    prefix=prefix.replace('puts "SIGNOFF ', 'puts "GRT_ESTIMATE ')
    if block!='mac_tile_fp4_core':
        prefix=prefix.replace("incr n; set percent", 'puts "GRT_OVER $kind $line"; incr n; set percent')
    assert 'wires $base' not in prefix
    prefix=prefix.replace('puts "WORST SETUP"', '''puts "GRT_OWN"
report_tns -max -digits 4
report_tns -min -digits 4
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
puts "WORST SETUP"''')
    return '# GRT estimate only. Never write or load signoff evidence.\n'+prefix+'''
puts "GRT_RULE"
report_tns -max -digits 4
report_worst_slack -max -digits 4
foreach {name from to} {reg clk clk in io clk out clk io thru io io} {
  puts "GRT_PATH $name"
  report_checks -path_delay max -from [get_clocks $from] -to [get_clocks $to] -digits 3 -sort_by_slack -group_path_count 1 -fields {slew fanout cap}
}
puts "GRT_DONE $block $corner $latency"
'''

def run(rootfs,home,run_name,corner,target,guided=None,input_bus=False,write_enables=False,edge_audit=False):
    target.mkdir(exist_ok=True,parents=True)
    db=home/'runs'
    def job(name):
        return json.loads((home/'jobs'/(name+'.json')).read_text())
    j=job(run_name)
    root=db/run_name
    block=j['block']
    assert j['ps']==1000 and j['run']==run_name and corner in ('TT','SS','FF')
    assert block in ('npu_edge_a','npu_edge_b','hbf_dat','mac_tile_fp4_core','npu_flash_end','npu_hbm_end')
    src=root/'src'
    inputs={}
    for name,digest in json.loads((root/'sources.json').read_text()).items():
        assert sha(Path(name))==sha(src/name)==digest,name
        inputs[name]=digest
    for name in ['busy.tcl','constraint.sdc','npu_cores.sdc','npu_joint.sdc','hbf_wr_cores.sdc',block+'.sdc']:
        p=Path('flow')/name
        assert sha(p)==sha(src/p),name
        inputs[str(p)]=sha(p)
    # Older workspace snapshot only printed a redundant per-pin debug line.
    current=Path('flow/signoff.tcl')
    assert (src/current).read_text().replace('puts "OVER $kind $line"; ','')==current.read_text()
    inputs[str(current)]=sha(current)
    kv=j['kv']
    env=dict(HOME='/tmp',PATH='/usr/bin:/bin',OMP_WAIT_POLICY='PASSIVE',BLOCK=block,
             NODE='asap7',CLK_PS='1000',CHECK_PS='1000',CORNER=corner)
    names=[]
    path=root/'results/asap7'/block/'base'
    argv=['bwrap','--die-with-parent','--ro-bind',str(rootfs),'/','--dev','/dev','--proc','/proc',
          '--tmpfs','/tmp','--tmpfs','/work','--tmpfs','/proj','--tmpfs','/macros','--chdir','/tmp','--clearenv']
    def mount(source,dest):
        assert source.exists(),source
        argv.extend(['--ro-bind',str(source.resolve()),dest])
    mount(Path('flow'),'/proj/flow')
    for name in ('5_1_grt.odb','5_1_grt.sdc','route.guide'):
        inputs[name]=sha(path/name)
    mount(path,'/tmp/input')
    if guided is not None:
        assert block in ('npu_edge_a','npu_edge_b','hbf_dat')
        inputs['guided_odb']=sha(guided)
        mount(guided,'/tmp/input/5_1_grt.odb')
    for child in kv.get('MACROS','').split():
        name=job(child)['block']
        assert '- '+name+' | '+child+' | accepted | ' in Path('flow/plan/judged.md').read_text(),child
        names.append(name)
        views=db/child/'views'
        model=name+'_'+corner+'.lib'
        inputs[child+'/'+model]=sha(views/model)
        mount(views,'/macros/'+name+'/views')
    if names:
        env['MACROS']=' '.join(names)
    if kv.get('RAMS'):
        rams=Path(kv['RAMS'])
        libs=list(sorted(rams.glob('*_'+corner+'.lib')))
        assert libs
        for f in libs:
            inputs['rams/'+f.name]=sha(f)
        mount(rams,'/rams')
    for k,v in env.items():
        argv.extend(['--setenv',k,v])
    path_tcl=target/'check.tcl'
    program=tcl(block)
    if input_bus:
        assert block=='npu_edge_a'
        marker='puts "WORST SETUP"'
        assert program.count(marker)==1
        bus=Path(__file__).with_name('bus')/'timing.tcl'
        program=program.replace(marker,bus.read_text()+'\n'+marker)
    if write_enables:
        assert block=='npu_edge_a'
        marker='puts "WORST SETUP"'
        assert program.count(marker)==1
        valid=Path(__file__).with_name('bus')/'valid_timing.tcl'
        program=program.replace(marker,valid.read_text()+'\n'+marker)
    if edge_audit:
        assert block=='npu_edge_a'
        before='puts "WORST SETUP"'
        end='puts "GRT_DONE $block $corner $latency"'
        assert program.count(before)==program.count(end)==1
        scan=Path(__file__).with_name('bus')/'closure'/'paths.tcl'
        program=program.replace(before,scan.read_text()+'\n'+before).replace(end,'audit_paths max\n'+end)
    path_tcl.write_text(program)
    inputs['check.tcl']=sha(path_tcl)
    manifest=target/(corner+'.json')
    manifest.write_text(json.dumps(dict(run=run_name,block=block,corner=corner,inputs=inputs),indent=2)+'\n')
    mount(path_tcl,'/tmp/check.tcl')
    argv.extend(['/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad','-exit','-no_init',
                 '-threads','1','-no_splash','/tmp/check.tcl'])
    subprocess.run(argv,check=True)
    assert inputs['5_1_grt.odb']==sha(path/'5_1_grt.odb')
    if guided is not None:
        assert inputs['guided_odb']==sha(guided)
    print('GRT_VALIDATED',block,corner,sha(manifest))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('rootfs','home','run_name','corner','target'):
        ap.add_argument(key,type=Path if key in ('rootfs','home','target') else str)
    ap.add_argument('--guided',type=Path,help='Use a second ODB with modified GRT guides, preserving the initial file.')
    ap.add_argument('--input-bus',action='store_true',help='Measure all edge A f_d input paths before applying the project pin budget.')
    ap.add_argument('--write-enables',action='store_true',help='Report all edge A f_v paths under the block timing constraints.')
    ap.add_argument('--edge-audit',action='store_true',help='Audit low-slack min and max paths on edge A.')
    run(**vars(ap.parse_args()))

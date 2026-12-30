"""Run the original signoff program and write a Liberty model for the parent."""
from pathlib import Path
import os,subprocess as sp,sys,json,hashlib
if not __debug__:raise ValueError()
def env(k):return Path(os.environ[k])
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main(folder,corner,mode):
    assert mode in ('check','run','no_export')
    assert corner in ('TT','FF','SS')
    r=env('r')
    root=env('rt')
    src=r/'npu_flash_end_asap7_1000_cg_gap10/src'
    db=env('vdb')/'full'
    old=env('parentdb')
    macros=dict(npu_rd_lane=env('validcase'),npu_link_host=r/'npu_link_host_asap7_1000_cg',
        ucie_adapter_wrap=r/'ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard')
    out=folder/corner
    out.mkdir(exist_ok=True,parents=True)
    views=folder/'views';views.mkdir(exist_ok=True)
    target=views/('npu_flash_end_'+corner+'.lib')
    if mode=='run':assert not target.exists()
    paths={}
    for name,dir in macros.items():
        leaf=f'{name}_{corner}.lib'
        paths[f'/macros/{name}/views/{leaf}']=dir/'views'/leaf
    expected=(env('jc')/'verified'/(corner+'.bound')).read_text().splitlines()
    for row,p in zip(expected[:3],paths.values(),strict=True):
        h,file=row.split('  ');assert p.resolve()==Path(file).resolve() and sha(p)==h
    for name,dir in macros.items():
        if name=='npu_rd_lane':
            if corner!='TT':continue
            dir=env('fg')/'power/child'
        leaf=f'signoff_{corner}.txt'
        paths[f'/macros/{name}/{leaf}']=dir/leaf
    for ext in ('odb','spef','sdc'):
        f='6_final.'+ext
        paths['/work/results/asap7/npu_flash_end/base/'+f]=(old if ext=='sdc' else db)/f
    args=['bwrap','--die-with-parent','--ro-bind',str(root),'/','--proc','/proc','--dev','/dev',
          '--tmpfs','/tmp','--tmpfs','/work','--tmpfs','/macros','--ro-bind',str(src),'/proj']
    for point,path in paths.items():
        assert path.is_file() and path.stat().st_size>100
        args+=['--ro-bind',str(path),point]
    for name in ['signoff.tcl','busy.tcl','constraint.sdc','npu_flash_end.sdc','npu_joint.sdc','npu_cores.sdc']:
        paths['/proj/flow/'+name]=src/'flow'/name
    assert expected[3].split('  ')[0]==sha(paths['/proj/flow/signoff.tcl'])
    record={k:sha(v) for k,v in paths.items()}
    manifest=out/'inputs.json'
    if manifest.exists():assert json.loads(manifest.read_text())==record
    else:
        manifest.write_text(json.dumps(record,indent=2)+'\n')
        (out/'sources.sha').write_text(''.join(record[k]+'  '+str(v)+'\n' for k,v in paths.items()))
    if mode!='no_export':args+=['--bind',str(views),'/work/views']
    args+=['--ro-bind',str(manifest),'/tmp/inputs.json','--ro-bind',str(Path(__file__).resolve().with_name('mounted.py')),'/tmp/check.py','--chdir','/work','--clearenv']
    for key,val in dict(HOME='/tmp',PATH='/usr/bin:/bin',MALLOC_ARENA_MAX='2',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
                        CLK_PS='1000',CHECK_PS='1000',NODE='asap7',BLOCK='npu_flash_end',CORNER=corner,MACROS=' '.join(macros)).items():
        args+=['--setenv',key,val]
    args+=['/opt/orfs-python/bin/python3','-B','/tmp/check.py',mode]
    sp.run(args,check=True)
    assert all(sha(p)==record[k] for k,p in paths.items())
    if mode=='run':assert target.stat().st_size>100000
    print('FULL_RUN_DONE',corner,mode)
if __name__=='__main__':main(Path(sys.argv[1]),*sys.argv[2:])

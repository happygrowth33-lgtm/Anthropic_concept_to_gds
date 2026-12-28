"""Reproduce selected checks on an isolated export of the reviewed commit.
Run from the repository root. The output directory must be outside that export.
The normal RTL and protocol wrapper are unchanged. Two extra cases change a single
advertised capability bit and its parity in the pre-existing no_answer stimulus.
"""
import sys, argparse, subprocess, os, tempfile, json, hashlib, shutil
from pathlib import Path
BASE='c7a349799b765724603b5a0f43693a98dc12babf'
CASES='starts,equal_low_ids,same_id_in_order,page_in_single_writes,blocked_port,blocked_channel,lost_flits,retrain,link_lost'
def archive(work,parts):
    with tempfile.TemporaryFile() as f:
        subprocess.run(['git','archive',BASE,*parts],stdout=f,check=True)
        f.seek(0)
        subprocess.run(['tar','-x','-C',str(work)],stdin=f,check=True)
def save(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
def chain(work,out):
    archive(work,['studies/soc_arch','studies/soc_models','results/engine_speed.json'])
    folder=work/'studies/soc_arch'
    subprocess.run(['cc','-O2','-fPIC','-shared','play_core.c','-lm','-o','play_core.so'],check=True,cwd=folder)
    sys.path[:0]=[str(folder),str(work/'studies/soc_models')]
    import runs_final as rf, play
    raw=(work/'results/engine_speed.json').read_bytes()
    runs=json.loads(raw)
    log=dict(base=BASE,source='results/engine_speed.json',sha256=hashlib.sha256(raw).hexdigest(),
             model='studies/soc_arch/runs_final.py',settings=rf.H,rows=[])
    for name,short,ctx in [('minimax-m4','m4',rf.CTX),('deepseek-v4.1-flash','v41f',(8000,114400))]:
        m,=[m for m in rf.ALL if m['file']==name]
        row,=[r for r in runs if (r['model'],r['rows'],r['channels'])==(short,32,4)]
        play.L=row['link_gbs']*1000*64
        for n in ctx:
            r=rf.one(m,n,rf.H,'base')
            log['rows'].append(dict(model=name,context=n,experts=row['experts'],stand_ins=row['stand_ins'],
                link_gbs=row['link_gbs'],hbm_share=r['k'],use=r['use']))
    save(out/'chain.json',log)
def simulate(work,out,kind):
    archive(work,['rtl','tb','third_party','rules'])
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}
    for key in ('TESTCASE','BUILD_ROOT','RESULTS','REUSE','LINK_FROM','CORE_FROM','PHY','D2D_LG','SEED','CASE','RTL'):
        env.pop(key,None)
    (work/'results').mkdir()
    cmd=['tb/ucie/adapter/run.py','func']
    if kind in ('stream','format6'):
        f=work/'tb/ucie/adapter/tb_ucie_adapter.sv'
        s=f.read_text()
        before="w == 2'd2 ? 32'h20 :"
        if s.count(before)!=1: raise ValueError('no_answer stimulus changed')
        mask={'stream':'10','format6':'08000000'}[kind]
        f.write_text(s.replace(before,"w == 2'd2 ? 32'h"+mask+" :"))
        env['TESTCASE']='no_answer'
    if kind=='link':
        cmd.insert(1,'link')
        env['TESTCASE']=CASES
    with (out/(kind+'.log')).open('w') as fp:
        subprocess.run([sys.executable,*cmd],env=env,cwd=work,stdout=fp,stderr=subprocess.STDOUT,check=True)
    shutil.copyfile(work/'results/ucie_adapter_tests.json',out/(kind+'.json'))
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('kind',choices=['chain','func','link','stream','format6'])
    ap.add_argument('out',type=Path)
    a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        (chain(Path(tmp),a.out) if a.kind=='chain' else simulate(Path(tmp),a.out,a.kind))

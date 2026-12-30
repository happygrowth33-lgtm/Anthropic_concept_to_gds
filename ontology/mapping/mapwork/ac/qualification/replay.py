"""Re-run only the storage and vertical-interface evidence on a clean source export."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = 'c7a349799b765724603b5a0f43693a98dc12babf'
TREES = {'rtl':'929497763ee30d52664e470c94c334e9c734ee9b',
         'tb':'63a037f90e6bc8a29f8b2b371577418b80a368d1'}
BOOT = 'first_start|service|warm|foreign|levels|half_a_stop|cattrip_stays|program_fails|reset_beside_a_command'
SUITES = {
    'cmd0': 'cmd PL_LG=4 STAGES=0', 'cmd': 'cmd PL_LG=4 STAGES=4', 'cmd8':'cmd PL_LG=4 STAGES=8',
    'boot': 'boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2', 'therm':'therm',
    'full':'full PL_LG=4 BLK_LG=3', 'scr':'full PL_LG=4 BLK_LG=3 SCR=1', 'nand':'nand PL_LG=6',
    'pair':'pair PL_LG=6', 'misuse':'misuse PL_LG=6', 'wrong69':'wrong PL_LG=4 BLK_LG=3 NBLK=69',
    'vertical':'vertical'
}
MEDIA = {'full','scr','nand','pair','misuse','wrong69'}
EXPECTED = {'cmd0':8,'cmd':8,'cmd8':8,'boot':9,'therm':10,'full':5,'scr':5,'nand':6,
            'pair':1,'misuse':10,'wrong69':6,'vertical':3}


def cmd(key):
    if key == 'vertical':
        return 'python ontology/mapping/mapwork/ac/qualification/vertical.py <export>'
    sub = 'hbf_blk' if key.startswith('cmd') else 'hbf_boot'
    prefix = 'SEED=1 ' + ("CASE='"+BOOT+"' " if key=='boot' else '')
    return prefix+'python tb/'+sub+'/run.py '+SUITES[key]


def collect(folder):
    data={'base':BASE,'trees':TREES,'vertical_sha256':hashlib.sha256((HERE/'vertical.py').read_bytes()).hexdigest(),
          'runs':{}}
    for key in SUITES:
        text=(folder/(key+'.log')).read_text()
        if key in ('wrong69','misuse'):
            tests=re.findall(r'^misuse (\d+): (.+)$',text,re.M)
            assert len(tests)==EXPECTED[key] and all('NOT NOTICED' not in t for _,t in tests)
            cases={'misuse_'+n:'pass' for n,_ in tests}
            notes=dict(tests)
        else:
            rows=re.findall(r'^\s*\*\* (\w+)\.(\w+)\s+(PASS|FAIL|SKIP)\s+',text,re.M)
            cases={name:v.lower() for _,name,v in rows if v!='SKIP'}
            notes={'skipped':[name for _,name,v in rows if v=='SKIP']}
            assert all(x=='pass' for x in cases.values()) and 'FAIL=0' in text
            if key=='vertical':
                notes['counters']=re.findall(r'checked (.+)$',text,re.M)
        assert len(cases)==EXPECTED[key],(key,cases)
        data['runs'][key]=dict(command=cmd(key),scope='model' if key in MEDIA else 'rtl',tests=cases,notes=notes)
    return data


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--collect',action='store_true',help='Read existing logs in the output folder')
    args=parser.parse_args()
    path=args.output.resolve()
    path.mkdir(parents=True,exist_ok=True)
    if not args.collect:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as archive:
            subprocess.run(['git','archive',BASE,'rtl','tb','rules','third_party'],stdout=archive,check=True)
            archive.seek(0)
            subprocess.run(['tar','-x','-C',tmp],stdin=archive,check=True)
            (Path(tmp)/'results').mkdir()
            for key,params in SUITES.items():
                env={**os.environ,'SEED':'1','PYTHONDONTWRITEBYTECODE':'1','KEEP':'1'}
                for name in ('CASE','BUILD_ONLY','COVER','PLUS','BUILD_ROOT','RESULTS','COCOTB_TEST_FILTER'):
                    env.pop(name,None)
                if key=='boot':
                    env['CASE']=BOOT
                if key=='vertical':
                    cli=[str(HERE/'vertical.py'),tmp]
                else:
                    cli=['tb/'+('hbf_blk' if key.startswith('cmd') else 'hbf_boot')+'/run.py',*params.split()]
                with (path/(key+'.log')).open('w') as f:
                    subprocess.run([sys.executable,*cli],env=env,cwd=tmp,stdout=f,stderr=subprocess.STDOUT,check=True)
    data=collect(path)
    (path/'storage.json').write_text(json.dumps(data,indent=2)+'\n')
    print({s:sum(len(m['tests']) for m in data['runs'].values() if m['scope']==s) for s in ('rtl','model')})


if __name__=='__main__':
    main()

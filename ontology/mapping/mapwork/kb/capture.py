"""Freeze the firmware contract from the exact design used in the SDD snapshot."""
from pathlib import Path
import ast
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ac.capture import BASE
HERE=Path(__file__).resolve().parent
TREES=('sw/ctl','rtl/hbf','rtl/link','rtl/soc','tb/soc','tools/soc','studies/soc_arch','rules')
RESULTS=('results/soc_integrated.json','results/soc_distributed.json')
SEED=1

def sha(data):
    return hashlib.sha256(data).hexdigest()

def rows(f):
    for line in (HERE/f).read_text().splitlines():
        if line and not line.startswith('#'):
            yield line.split('|')

def save(name,data):
    (HERE/name).write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')

def firmware(root):
    """Emit unsigned constants directly into a section using the target compiler, never host sizeof."""
    out=root/'out'
    cmd=[sys.executable,'-B','sw/ctl/build.py','--out',str(out)]
    subprocess.run(cmd,cwd=root,check=True)
    hashes={k:sha((out/k).read_bytes()) for k in ('ctl.bin','rom.hex')}
    files={f:(root/'sw/ctl'/f).read_text() for f in ('box.h','hal.h','ctl.h')}
    signals={}
    for f in ('hal.h','box.h'):
        for enum in re.findall(r'enum\s*\{([^}]+)\}',files[f]):
            for item in enum.split(','):
                k=item.strip().split('=')[0].strip()
                signals[k]=k
    for k in ('ROM_BASE','TIMER','SYS','UART','RAM_BASE','PKT','COUNTERS','BUS','WINDOW','WD_KEY',
              'BOX_MAGIC','BOX_AUTO','TABLE_MAGIC','IMAGE_HEAD','IMAGE_MAGIC','NCH','DMA_WRITE','DMA_LIST','DMA_IN_WINDOW'):
        signals[k]=k
    for macro,args in re.findall(r'^#define (\w+)(\([^)]*\))? R32\(',files['hal.h'],re.M):
        sig=macro+re.sub(r'\w+','0',args)
        signals[macro]='(u32)&'+sig
    signals['LINK31']='(u32)&LINK(31,0)'
    fields=[]
    for enum,struct_name in (('box','box_t'),('fault','fault_t'),('table','table_t')):
        body=next(x for x,y in re.findall(r'typedef struct\s*\{([^{}]*(?:(?:\{[^{}]*\})[^{}]*)*)\}\s*(\w+);',
                  re.sub(r'//.*','',files['box.h']+'\n'+files['ctl.h'])) if y==struct_name)
        signals[struct_name]='sizeof('+struct_name+')'
        for decl in body.strip().split(';'):
            if not decl.strip():continue
            dtype,names=decl.strip().split(None,1)
            for name in names.split(','):
                field=name.strip().split('[')[0]
                key=enum+'.'+field
                signals[key]='__builtin_offsetof('+struct_name+','+field+')'
                signals[key+'.size']='sizeof((('+struct_name+'*)0)->'+field+')'
                fields.append((enum,field,dtype))
    c='#include "ctl.h"\n__attribute__((section(".values"))) const u32 constants[]={\n'+',\n'.join(signals.values())+'\n};\n'
    (out/'abi.c').write_text(c)
    arch=ast.literal_eval(re.search(r'^ARCH = (.+)$',(root/'sw/ctl/build.py').read_text(),re.M)[1])
    subprocess.run(['clang',*arch,'-ffreestanding','-Isw/ctl','-c','out/abi.c','-o','out/abi.o'],cwd=root,check=True)
    subprocess.run(['llvm-objcopy','--only-section=.values','-O','binary','out/abi.o','out/values'],cwd=root,check=True)
    constants=dict(zip(signals,struct.unpack('<'+'I'*len(signals),(out/'values').read_bytes()),strict=True))
    assert constants['LINK31']==0x302f0000 and constants['table_t']==128 and constants['fault_t']==16
    return dict(compiler=subprocess.check_output(['clang','--version'],text=True).splitlines()[0],arch=arch,
                hashes=hashes,constants=constants,fields=fields,
                lengths={k:(out/k).stat().st_size for k in ('ctl.bin','rom.bin')})

def export(root):
    with tempfile.TemporaryFile() as archive:
        subprocess.run(['git','archive',BASE,*TREES,*RESULTS,'docs/design/hbf_read.md'],stdout=archive,cwd=HERE.parents[3],check=True)
        archive.seek(0)
        subprocess.run(['tar','-x','-C',root],stdin=archive,check=True)

def inputs(root):
    c=[sys.executable,'-B','rtl/hbf/gen_csr.py']
    subprocess.run([*c,'--check'],cwd=root,check=True)
    regs=json.loads(subprocess.check_output([*c,'--json'],cwd=root))
    docs={f:json.loads((root/f).read_bytes()) for f in RESULTS}
    trees={p:subprocess.check_output(['git','rev-parse',BASE+':'+p],text=True).strip() for p in TREES}
    return dict(commit=BASE,trees=trees,regs=regs,package=docs,digests={p:sha((root/p).read_bytes()) for p in RESULTS})

RTL=dict(C='soc/ctl_core',U='soc/ctl_uart',P='soc/pkt_if',D='soc/dma_regs',L='link/npu_link_csr',E='link/npu_link_events',A='hbf/hbf_aon')
def decoder(code):
    return 'rtl/'+RTL[code[0]]+'.sv:'+code[1:]

def sources(root):
    refs={decoder(r[4]) for r in rows('registers.psv')}
    refs.update(r[3] for r in rows('steps.psv'))
    refs.update('sw/ctl/'+r[3] for r in rows('codes.psv'))
    for r in rows('topics.psv'):
        refs.update(r[-1].split())
    files={f.split(':')[0] for f in refs}
    files.update(['sw/ctl/'+f+'.h' for f in ('box','hal','ctl')])
    files.add('rtl/hbf/hbf_csr_pkg.sv')
    lines={p:(root/p).read_text().splitlines() for p in sorted(files)}
    return dict(headers={p:l for p,l in lines.items() if p.endswith(('.h','_pkg.sv'))},
                anchors={r:lines[r.split(':')[0]][int(r.split(':')[1])-1].strip() for r in sorted(refs)},
                sha256={p:sha((root/p).read_bytes()) for p in sorted(files)})

def run_dma(root):
    bench=HERE/'tb_fw_dma.sv'
    design='rtl/soc/dma_regs.sv'
    subprocess.run(['verilator','--binary','-CFLAGS','-std=c++20','--timing','--assert','-Wno-PINMISSING',
                    '-j','2','--top-module','tb_fw_dma','--Mdir',str(root/'reg'),design,str(bench)],
                   cwd=root,check=True,stdout=subprocess.DEVNULL)
    out=subprocess.check_output([str(root/'reg/Vtb_fw_dma')],text=True)
    checks=[l.split()[1] for l in out.splitlines() if l.startswith('PASS ')]
    assert checks=='reset full_word descriptor_and_refusal done_pop error_peek_pop window_w1c'.split()
    save('dma.json',dict(commit=BASE,rtl_sha256=sha((root/design).read_bytes()),bench_sha256=sha(bench.read_bytes()),
                         tool=subprocess.check_output(['verilator','--version'],text=True).strip(),checks=checks))

def replay(root):
    env={**os.environ,'FW':str(root/'out'),'BUILD_ROOT':str(root/'scratch'),'SEEDS':str(SEED),
         'RESULT':str(root/'virtual.json'),'CC':'gcc','PYTHONDONTWRITEBYTECODE':'1'}
    subprocess.run([sys.executable,'-B','tb/soc/ctl/fw_virt.py'],env=env,cwd=root,check=True)
    return json.loads((root/'virtual.json').read_text())

def main():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        export(root)
        info=inputs(root)
        info['abi']=firmware(root)
        info['source']=sources(root)
        if '--dma' in sys.argv or '--replay' in sys.argv:
            run_dma(root)
        if '--replay' in sys.argv:
            tests=replay(root)
            assert tests['program']==info['abi']['hashes']['ctl.bin']
            save('virtual.json',tests)
        tests=json.loads((HERE/'virtual.json').read_text())
        assert tests['program']==info['abi']['hashes']['ctl.bin']
        print(len(info['regs']),len(info['abi']['fields']),len(tests['tests']))
        save('snapshot.json',info)

if __name__=='__main__':
    main()

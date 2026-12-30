"""Prepare an isolated two-bank floorplan using the existing stagger synthesis."""
from pathlib import Path
import difflib, hashlib, json, shutil, sys

here = Path(__file__).resolve().parent
stage = Path("results/asap7/npu_hbm_end/base")
placement = Path("src/flow/npu_hbm_end_place.txt")


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(parent, dest):
    assert parent.name == 'npu_hbm_end_asap7_1000_cg_stagger'
    assert not dest.exists()
    source = json.loads((parent/'sources.json').read_text())
    assert len(source) == 5 and all(sha(parent/'src'/k) == h for k,h in source.items())
    name = 'flow/npu_hbm_end_place.txt'
    text = (parent/placement).read_text()
    change = text
    for bit,old,new in [(14,'223.776','223.344'),(15,'235.440','231.120')]:
        line = f'u_hw.ram.u_m.m.col?{bit}?.u_ram {old} 34.560 R0\n'
        assert text.count(line) == 1
        change = change.replace(line,line.replace(old,new))
    assert len([s for s in text.splitlines() if s.startswith('u_')]) == 24
    assert len([1 for a,b in zip(text.splitlines(),change.splitlines()) if a != b]) == 2
    dest.mkdir(parents=True)
    shutil.copytree(parent/'src', dest/'src', symlinks=True)
    shutil.copytree(parent/'objects', dest/'objects', symlinks=True)
    shutil.copy2(parent/'sources.json',dest/'sources.json')
    (dest/stage).mkdir(parents=True)
    names = ['1_1_yosys_canonicalize.rtlil','1_2_yosys.v','1_2_yosys.sdc','1_synth.odb','1_synth.sdc']
    for n in names:
        shutil.copy2(parent/stage/n,dest/stage/n)
    (dest/placement).write_text(change)
    checks = [stage/n for n in names]+[Path('sources.json')]
    checks += [p.relative_to(parent) for p in (parent/'src').rglob('*') if p.is_file() and p.relative_to(parent)!=placement]
    hashes = {str(f):sha(parent/f) for f in checks}
    assert all(sha(dest/f)==h for f,h in hashes.items())
    shared = {n:hashes[str(stage/n)] for n in names}
    shared.update(source)
    manifest=dict(parent=parent.name,changed_sram_x_nm={'14':[223776,223344],'15':[235440,231120]},
                  die_nm=[243648,64800],clearance_east_nm=[2592,6912],gap_14_15_nm=[6048,2160],
                  same_files=len(hashes),common_input_sha256=shared,
                  placement_sha256=[sha(parent/placement),sha(dest/placement)])
    target=here/'measured/pair'
    target.mkdir(exist_ok=True)
    (target/'inputs.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (dest/'shared.json').write_text(json.dumps(hashes,indent=1)+'\n')
    delta = difflib.unified_diff(text.splitlines(True),change.splitlines(True),'a/'+name,'b/'+name)
    (here/'east_pair.patch').write_text(''.join(delta))
    print('Verified',len(hashes),'shared inputs. New trial',dest.name)


if __name__=='__main__':
    prepare(*map(Path,sys.argv[1:]))

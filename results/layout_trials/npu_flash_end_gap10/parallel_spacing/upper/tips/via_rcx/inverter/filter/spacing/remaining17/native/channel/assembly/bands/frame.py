"""Insert the clipped flash in the actual joined hierarchy without transforming channel or strip metal."""
from pathlib import Path
import hashlib,json,sys
folder,stage,src=map(Path,sys.argv[1:])
def sha(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
n=folder/'npu_channel_r3_trial.gds'
tag=json.loads((folder/'joined.json').read_text())
assert sha(n)==tag['sha256']
assert sha(src)==tag['source_flash']
clip=stage/'isolated.gds'
data=clip.read_bytes()
assert data[:4].hex()=='00060002' and data[-4:].hex()=='00040400'
assert data.count(b'\x06\x06npu_flash_end\0')==1
with n.open('rb') as f:
    start=f.read(62)
    # Only BGNLIB creation and modification timestamps differ.
    assert start[:10]==data[:10] and start[34:]==data[34:62] and start[10:34]==bytes(24)
    data=start+data[62:]
    f.seek(src.stat().st_size-4)
    tail=f.read()
assert tail[2:4]==bytes.fromhex('0502') and tail[-4:]==data[-4:]
out=stage/'combined.gds'
with out.open('xb') as f:f.write(data[:-4]);f.write(tail)
with out.open('rb') as f:
    assert f.read(len(data)-4)==data[:-4] and f.read()==tail
meta=dict(joined=tag['sha256'],source_flash=tag['source_flash'],isolated=sha(clip),combined=sha(out),
          cropped_bands_nm=[['-inf',5500],[1339000,'+inf']],preserved_parent_bytes=len(tail),
          offset_nm=6598848,adapter_nm=[108432,1257984],adapter_orientation='R0',whole_elements=True)
(stage/'crop.json').write_text(json.dumps(meta,indent=1)+'\n')
print('CROP_OK',len(data),len(tail),meta['combined'])

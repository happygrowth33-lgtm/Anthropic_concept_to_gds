"""Continue a verified, immutable prefix on the same GDS and deck, with disk-backed geometry.
A separate cache and manifest track the new binary. The previous cache is read-only.
"""
from pathlib import Path
import json,os,sys,hashlib,gzip,fcntl
from resumable import deck,mdrc,sha,encode,save
from probe import setup,original

if not __debug__:
    raise RuntimeError('Assertions required')


def run():
    raw=Path('/tmp/6_final.gds')
    out=Path('/work/drc.json')
    cache=Path('/tmp/cache')
    prefix=Path('/tmp/previous')
    lock=(cache/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert not (cache/'audit.json').exists()
    stamp=setup()
    old=sorted(prefix.glob('*.gz'))
    last=len(old)-1
    assert last==832 and [int(p.stem) for p in old]==list(range(last+1))
    cfg=dict(previous_manifest=stamp,previous_calls=len(old),gds=sha(raw),
             code={p.name:sha(p) for p in [Path(__file__),Path(mdrc.E._name),Path('/tmp/probe.py')]},
             library_mode='disk-backed GDS arrays',prefix_verified=[832,1,816])
    manifest=cache/'inputs.json'
    if not manifest.is_file():
        assert not list(cache.glob('*.gz'))
        save(manifest,encode(cfg))
    assert json.loads(manifest.read_text())==cfg
    version=sha(manifest)
    pending=sorted(cache.glob('*.gz'))
    boundary=last+len(pending)
    assert [int(p.stem) for p in pending]==list(range(last+1,boundary+1))
    before=deck.one
    count=0
    markers=0
    exact=False
    def check(job):
        nonlocal count,markers,exact
        i=count
        count+=1
        assert (i==0)==(job=='latchup')
        if i<=last:
            value=original(i,job,stamp)
        else:
            dst=cache/f'{i:06}.gz'
            key=hashlib.sha256(encode([version,i,job])).hexdigest()
            if i<=boundary:
                row=json.loads(gzip.decompress(dst.read_bytes()))
                value=row['result']
                assert row['key']==key and row['sha']==hashlib.sha256(encode(value)).hexdigest()
            else:
                assert exact and not dst.exists()
                value=before(job)
                blob=encode(dict(key=key,sha=hashlib.sha256(encode(value)).hexdigest(),result=value))
                save(dst,gzip.compress(blob,compresslevel=1,mtime=0))
        if i==boundary:
            actual=before(job)
            assert encode(value)==encode(actual),i
            exact=True
            print('DRC_BOUNDARY_MATCH',i,flush=True)
        if i:
            markers+=len(value[0])
            if i%10==0 or i>=boundary:
                print('DRC_PROGRESS',i,markers,'markers','cached',min(i,boundary)+1,flush=True)
        return value
    deck.one=check
    try:
        deck.main(str(raw),str(out),1)
    finally:
        deck.one=before
    result=json.loads(out.read_text())
    assert count==result['windows']+1==991 and result['rules_checked']==266
    assert result['violations']==markers+sum(k['beyond_30_um'] for k in result['latchup'].values())
    assert len(old)+len(list(cache.glob('*.gz')))==count
    assert sha(raw)==cfg['gds'] and sha(manifest)==version and sha(prefix/'inputs.json')==stamp
    report=dict(gds_sha256=cfg['gds'],windows=990,markers=result['violations'],report=sha(out),
                database=sha(out.with_suffix('.lyrdb.gz')),boundary_confirmed=exact,cached_calls=boundary+1,
                previous_calls=len(old),original_manifest=stamp,current_manifest=version,mode=cfg['library_mode'])
    save(cache/'audit.json',encode(report))
    print('DRC_COMPLETE',json.dumps(report),flush=True)


if __name__=='__main__':
    run()

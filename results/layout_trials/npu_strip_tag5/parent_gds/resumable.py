"""Checkpoint the project's single-worker ASAP7 deck after each completed core.

The normal main() still defines the core list, reductions, report and marker database.
The input digest includes all rule code, GDS bytes, library and hidden macro list.
"""
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import drc_asap7 as deck
import mdrc


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def encode(o):
    return json.dumps(o,sort_keys=True,separators=(',',':')).encode()


def save(path,data):
    tmp=path.with_suffix('.partial')
    tmp.write_bytes(data)
    tmp.replace(path)


def run(gds,output,cache):
    cache.mkdir(exist_ok=True,parents=True)
    lock=(cache/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    modules=[Path(__file__),Path(deck.__file__),Path(mdrc.__file__),Path(mdrc.E._name),
             Path(mdrc.DECK),Path(mdrc.__file__).with_name('drc_own.py')]
    cfg=dict(gds=sha(gds),code={f.name:sha(f) for f in modules},macros=os.getenv('MACROS',''),
             db_window=deck.WINDOW,halo=deck.MARGIN)
    manifest=cache/'inputs.json'
    if manifest.is_file():
        assert json.loads(manifest.read_text())==cfg,'cache belongs to other inputs'
    else:
        assert not list(cache.glob('*.gz'))
        save(manifest,encode(cfg))
    stamp=sha(manifest)
    original=deck.one
    previous=sorted(cache.glob('*.gz'))
    count=0
    total=0
    replayed=0
    last=time.monotonic()
    def check(job):
        nonlocal count,total,replayed,last
        index=count
        item=cache/f'{index:06}.gz'
        count+=1
        assert (index==0)==(job=='latchup')
        key=hashlib.sha256(encode([stamp,index,job])).hexdigest()
        if item.is_file():
            assert previous[index]==item
            obj=json.loads(gzip.decompress(item.read_bytes()))
            value=obj['result']
            assert obj['key']==key and obj['sha']==hashlib.sha256(encode(value)).hexdigest()
            if index==len(previous)-1:
                fresh=original(job)
                assert encode(fresh)==encode(value),'restart boundary mismatch'
                print('DRC_BOUNDARY_MATCH',index,flush=True)
            replayed+=1
        else:
            assert index>=len(previous),'missing checkpoint'
            value=original(job)
            encoded=encode(dict(key=key,result=value,sha=hashlib.sha256(encode(value)).hexdigest()))
            save(item,gzip.compress(encoded,compresslevel=1,mtime=0))
        if index:
            total+=len(value[0])
            if index==1 or index%10==0:
                print('DRC_PROGRESS',index,total,'markers','cached',replayed,'elapsed_s',round(time.monotonic()-last),flush=True)
        return value
    deck.one=check
    try:deck.main(str(gds),str(output),1)
    finally:deck.one=original
    summary=json.loads(output.read_text())
    assert count==summary['windows']+1==len(list(cache.glob('*.gz')))
    assert total+sum(k['beyond_30_um'] for k in summary['latchup'].values())==summary['violations']
    assert sha(gds)==cfg['gds'] and sha(manifest)==stamp
    result=dict(gds_sha256=cfg['gds'],windows=summary['windows'],cached_calls=replayed,
                boundary_confirmed=bool(replayed),markers=summary['violations'],report=sha(output),
                database=sha(output.with_suffix('.lyrdb.gz')))
    save(cache/'audit.json',encode(result))
    print('DRC_COMPLETE',json.dumps(result),flush=True)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    run(*map(Path,sys.argv[1:]))

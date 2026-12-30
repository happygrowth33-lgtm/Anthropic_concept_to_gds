"""Introduce controlled open/short/array mistakes only in disposable copies."""
from pathlib import Path
import json
import sys
from arrays import sha


def corrupt(folder):
    import klayout.db as db
    src=folder/'npu_channel_parent.gds'
    assert sha(src)==json.loads((folder/'stream.json').read_text())['sha256']
    for test in ('open','short','power'):
        ly=db.Layout()
        ly.read(str(src))
        t=ly.top_cell()
        if test=='open':
            next(i for i in t.each_inst() if i.cell.name=='VIA_VIA67').delete()
        if test=='short':
            # Join two adjacent M4 output/input landings on one edge.
            items=sorted([(p.bbox().bottom,p.bbox().top,p.bbox().right)
                          for p in t.shapes(ly.layer(40,251)).each() if p.bbox().left==0])
            a,b=items[:2]
            assert a[1]<b[0] and a[2]==b[2]
            t.shapes(ly.layer(40,0)).insert(db.Box(32,a[0],96,b[1]))
        if test=='power':
            # Drop one column from the 107-column VSS AREF. Retain all via masters.
            item=next(i for i in t.each_inst() if i.na==312 and i.nb==107)
            old=item.cell_inst
            assert item.property(1)=='VSS' and old.b.x==24000
            old.nb=106
            item.cell_inst=old
            assert item.nb==106
        dest=folder/f'test_{test}.gds'
        assert not dest.exists()
        ly.write(str(dest))
        assert sha(src)!=sha(dest)
        print('CREATED_TEST',test)
        ly.destroy()


def check(folder,src):
    from signals import inspect,clean
    negative={}
    for name in ('open','short'):
        result=inspect(folder/f'test_{name}.gds',folder/'synth.json',src)
        assert not clean(result) and result[name+'s']==1
        negative[name]={k:result[k] for k in ('opens','shorts','unsupported_cuts','missing_metal','isolated_metal')}
    # Same process, real layout reloaded last, extraction must reset its graph.
    fresh=inspect(folder/'npu_channel_parent.gds',folder/'synth.json',src)
    assert fresh==json.loads((folder/'signals.json').read_text()) and clean(fresh)
    (folder/'signal_controls.json').write_text(json.dumps(negative,indent=2)+'\n')
    print('SIGNAL_CONTROLS',negative)


def rail_check(folder,original):
    import klayout.db as db
    from power import power
    ly=db.Layout()
    ly.read(str(folder/'test_power.gds'))
    try:power(ly,original)
    except AssertionError as e:
        assert str(e)=='missing arrays 312',str(e)
        print('POWER_CONTROL rejected missing 312 arrays')
    else:raise ValueError('missing power sites not rejected')


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    mode=sys.argv[1]
    if mode=='write':corrupt(Path(sys.argv[2]))
    elif mode=='signals':check(Path(sys.argv[2]),Path(sys.argv[3]))
    elif mode=='power':rail_check(Path(sys.argv[2]),Path(sys.argv[3]))
    else:raise ValueError(mode)

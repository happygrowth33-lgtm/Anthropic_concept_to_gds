"""Select both variants after resolving the two overlapping patches on data bit 1855."""
from pick import *
def final(base,folder):
    opts=json.loads((folder/'possible.json').read_text())
    q=opts[6]
    assert q['id']==7 and q['b']['net']=='r_lp_data[1855]' and q['overlap']==8
    assert q['b']['span']==[501483,501587] and q['a']['tip']==501491
    tiny=dict(net=q['b']['net'],layer=40,delta=[501483,1345776,501491,1345800],anchor=[501561,1345788])
    # Replace the two overlapping 17 nm and 10 nm ends by one 9 nm end.
    replace=[dict(**tiny,box=[501483,1345776,501500,1345800],reduced=[501491,1345776,501500,1345800],trim=8),
             dict(**tiny,box=[501490,1345776,501500,1345800],reduced=None,trim=0)]
    for tag,clocks in [('held',False),('flex',True)]:
        items=choose(opts,clocks,other=(7,))+replace
        (folder/(tag+'.edits')).write_text(json.dumps(items,indent=1)+'\n')
        write(base,folder/(tag+'.gds'),items)
if __name__=='__main__':final(*map(Path,sys.argv[1:]))

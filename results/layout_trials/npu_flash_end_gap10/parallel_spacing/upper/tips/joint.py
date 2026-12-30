"""Rebalance the two neighboring data returns. Keep the new parallel extent at 44 nm."""
from pick import *
def join(base,folder):
    assert json.loads((folder/'flex.json').read_text())['markers']==[
      ['M4.S.5',2005964,5383008,2006108,5383008],['M4.S.5',2005964,5383104,2006108,5383104]]
    extra=dict(net='r_lp_data[1854]',layer=40,box=[501483,1345728,501535,1345752],
               extension=8,delta=[501527,1345728,501535,1345752],track=1345740,
               old_end=501527,side='right',old=[501387,501527])
    for src,tag in [('held','fixed'),('flex','joint')]:
        items=json.loads((folder/(src+'.edits')).read_text())+[extra]
        (folder/(tag+'.edits')).write_text(json.dumps(items,indent=1)+'\n')
        write(base,folder/(tag+'.gds'),items)
if __name__=='__main__':join(*map(Path,sys.argv[1:]))

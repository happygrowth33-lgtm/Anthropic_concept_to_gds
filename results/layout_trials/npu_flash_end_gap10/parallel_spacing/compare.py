"""Compare the lower M4/M5 subset with independently saved full-GDS windows."""
from collections import Counter
import gzip,json,hashlib
from pathlib import Path
import sys

def digest(s):
    return hashlib.sha256(json.dumps(s,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def main(cache,baseline):
    region=json.loads(baseline.read_text())
    bound=region['max_y_nm']*4
    conf=json.loads((cache/'inputs.json').read_text())
    assert conf['gds']=='62f095c39d04e8af9440309a000ba152028472183f59dac4c15b1940d13c15b1'
    assert (conf['db_window'],conf['halo'])==(30,2)
    marks=[]
    for i in range(1,67):
        obj=json.load(gzip.open(cache/('%06d.gz'%i)))
        assert digest(obj['result'])==obj['sha']
        for code,who,box,_ in obj['result'][0]:
            if code.startswith(('M4.','M5.')) and box[1]+box[3]<2*bound:
                marks.append((code,*box))
    before=Counter(marks)
    local=Counter(map(tuple,region['markers']))
    print('lower parent',len(marks),'local',local.total(),'delta',(before-local).total(),(local-before).total())
    assert before==local and len(region['rules'])==20 and len(marks)==1044
    print('PARENT_VERIFIED',conf['gds'],digest(sorted(marks)))
if __name__=='__main__':main(*map(Path,sys.argv[1:]))

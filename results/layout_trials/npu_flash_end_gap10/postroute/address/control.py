"""Require byte-identical control GDS records, allowing only the two date fields."""
import struct,sys,hashlib,json
from pathlib import Path
def compare(a,b):
    x=a.read_bytes()
    y=b.read_bytes()
    assert len(x)==len(y),(len(x),len(y))
    pos=0
    times=0
    records=0
    while pos<len(x):
        n,tag,dtype=struct.unpack_from('>HBB',x,pos)
        assert n>=4 and n%2==0
        if tag in (1,5):
            assert n==28 and dtype==2 and y[pos:pos+4]==x[pos:pos+4]
            times+=1
        elif x[pos:pos+n]!=y[pos:pos+n]:
            raise AssertionError((pos,n,tag,x[pos:pos+40],y[pos:pos+40]))
        pos+=n
        records+=1
    assert pos==len(x)
    return dict(original=hashlib.sha256(x).hexdigest(),control=hashlib.sha256(y).hexdigest(),size=len(x),
                records=records,dates_checked_by_header_only=times,other_bytes_identical=True)
if __name__=='__main__':
    result=compare(*map(Path,sys.argv[1:3]))
    Path(sys.argv[3]).write_text(json.dumps(result,indent=2)+'\n')
    print('REFERENCE_REPRODUCED',result['size'],result['records'])

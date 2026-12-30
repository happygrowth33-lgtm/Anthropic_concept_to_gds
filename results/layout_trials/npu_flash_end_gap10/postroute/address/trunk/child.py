"""Hash the written child cell, independent of the parent merge recipe and stream timestamps."""
from collections import Counter
from pathlib import Path
import hashlib,json,mmap,struct,sys

def readcell(path, name='npu_rd_lane'):
    tag=name.encode()
    if len(tag)%2:tag+=b'\x00'
    key=struct.pack('>HBB',len(tag)+4,6,6)+tag
    with path.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
        start=m.find(key)
        assert start>28 and m[start-28:start-24]==b'\x00\x1c\x05\x02'
        assert m.find(key,start+1)==-1
        units=m.find(b'\x00\x14\x03\x05',0,start)
        assert 0<units<4096
        n=start
        # KLayout may emit cell references and shapes in a new order on merge.
        # Split ONLY at record boundaries, never at a byte pattern inside a coordinate.
        # Sort complete records per element, retaining transforms, properties and duplicates.
        kinds=Counter()
        elements=[]
        begin=None
        while n<len(m):
            size,code=struct.unpack_from('>HB',m,n)
            assert size>=4 and size%2==0 and size+n<=len(m)
            if code in (8,9,10,11,12,20,21,45):
                assert begin is None
                begin=n
            elif code==17:
                assert begin is not None and size==4
                elements.append(m[begin:n+size])
                begin=None
            elif begin is None:
                assert code in (6,7)
            kinds[code]+=1
            n+=size
            if code==7:break
        assert kinds[6]==kinds[7]==1 and not kinds[5]
        assert kinds[8]>0 and kinds[10]+kinds[11]>0
        assert begin is None and len(elements)==kinds[17]
        elements.sort()
        h=hashlib.sha256()
        for elem in elements:
            h.update(struct.pack('>I',len(elem)))
            h.update(elem)
        return dict(elements=len(elements),sorted_sha256=h.hexdigest(),cell=name,units=m[units:units+20].hex(),bytes=n-start,records=sum(kinds.values()),
                    direct_refs=kinds[10]+kinds[11],boundaries=kinds[8],sha256=hashlib.sha256(memoryview(m)[start:n]).hexdigest())

def audit(trial, clock, original, dest):
    child,parent,ref=map(readcell,(trial,clock,original))
    print('GDS_CHILD_CHECK',child,parent,ref)
    assert {k:v for k,v in child.items() if k!='sha256'}=={k:v for k,v in parent.items() if k!='sha256'}
    assert ref['sorted_sha256']!=parent['sorted_sha256'] and ref['units']==parent['units']
    dest.write_text(json.dumps(dict(lane=child,read_back_from_parent=parent,accepted_R2=ref),indent=2)+'\n')
if __name__=='__main__':audit(*map(Path,sys.argv[1:]))

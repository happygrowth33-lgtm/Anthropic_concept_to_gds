"""Check all GDSII records of the initial, re-encoded, and two-track-shifted streams."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import mmap
import struct
import sys


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def compare(first, native, shifted):
    assert len(first)==len(native)==len(shifted)
    left, moved = [], []
    start, layer, shape, name, pathtype, cell = None, None, None, None, None, None
    counts = Counter()
    pos = records = dates = cells = 0
    header = struct.Struct(">HBB")
    while pos < len(native):
        length, tag, kind = header.unpack_from(native,pos)
        end = pos+length
        assert length>=4 and length%2==0 and end<=len(native)
        data = native[pos:end]
        if tag in (1,5):  # BGNLIB or BGNSTR contain two timestamps and nothing else
            assert data[:4]==first[pos:pos+4]==shifted[pos:pos+4] and kind==2 and length==28
            dates+=1
        elif data!=first[pos:end] or data!=shifted[pos:end]:
            assert tag==16 and kind==3 and start is not None and cell=="npu_rd_lane"
            assert data[:4]==first[pos:pos+4]==shifted[pos:pos+4] and length in (12,20)
            assert (shape==9 and pathtype==2 and length==20) or (shape==10 and length==12)
            def coords(stream):
                numbers=struct.unpack_from(">"+str((length-4)//4)+"i",stream,pos+4)
                assert all(n%4==0 for n in numbers)
                return [n//4 for n in numbers]
            a,b,c=coords(first),coords(native),coords(shifted)
            if a!=b:
                assert shape==9 and a==b[2:]+b[:2]
                left.append(dict(layer=layer,old_nm=a,new_nm=b))
            if b!=c:
                assert c==[429392 if i%2 and v==429520 else v for i,v in enumerate(b)]
                moved.append(dict(layer=layer if shape==9 else name,old_nm=b,new_nm=c))
        if tag==6:
            cell=data[4:].rstrip(b'\0').decode("ascii")
            cells+=1
        elif tag==7:
            cell=None
        elif tag in (8,9,10,11,12,20,21,45):
            assert start is None and cell
            start,shape,pathtype,layer,name=pos,tag,None,None,None
            counts[tag]+=1
        elif tag==17:
            assert start is not None
            start=None
        elif tag==13:
            layer=int.from_bytes(data[4:],"big")
        elif tag==18:
            name=data[4:].rstrip(b'\0').decode("ascii")
        elif tag==33:
            pathtype=int.from_bytes(data[4:],"big")
        pos=end
        records+=1
    assert start is None and pos==len(native) and dates==cells+1
    assert len(left)==6
    expected={50:[4188,429520,4188,429708],60:[1360,429520,4188,429520],
              70:[1360,331280,1360,429520],"VIA_VIA56":[4188,429520],"VIA_VIA67":[1360,429520]}
    assert len(moved)==5 and {e["layer"]:e["old_nm"] for e in moved}==expected
    return dict(bytes_per_gds=len(native),records=records,structures=cells,elements=sum(counts.values()),
                ignored_timestamps=dates,reversed_symmetric_paths=left,control_geometry_equal=True,
                shifted_elements=moved,other_records_identical=True,
                scope="All streams. Six two-point PATHTYPE 2 paths have exchanged endpoints in the control. One physical ECO moves three wire ends or runs and two via references.")


if __name__=="__main__":
    paths=list(map(Path,sys.argv[1:4]))
    with paths[0].open('rb') as a, paths[1].open('rb') as b, paths[2].open('rb') as c:
        result=compare(*(mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) for f in (a,b,c)))
    result['sha256']=dict(zip(['series','native','shifted'],map(digest,paths)))
    Path(sys.argv[4]).write_text(json.dumps(result,indent=2)+"\n")
    print("Checked",result["records"],"records and",result["elements"],"elements")

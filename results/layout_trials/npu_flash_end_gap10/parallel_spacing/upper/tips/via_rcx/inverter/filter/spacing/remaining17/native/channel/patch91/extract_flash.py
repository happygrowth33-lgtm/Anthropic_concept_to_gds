"""Extract the byte-identical standalone R4 flash GDS from the compressed trial channel."""
import hashlib, gzip,sys
from pathlib import Path
if not __debug__:raise RuntimeError('checks required')
def run(channel,output):
    base=Path(__file__).resolve().parent
    head=(base/'flash-header.bin').read_bytes()
    assert len(head)==62
    blob=hashlib.sha256()
    standalone=hashlib.sha256()
    with gzip.open(channel,'rb') as src,output.open('xb') as out:
        first=src.read(62)
        assert first[:10]==head[:10] and first[34:]==head[34:]
        blob.update(first)
        out.write(head);standalone.update(head)
        left=396324646-66
        while left:
            chunk=src.read(min(left,1048576))
            assert chunk
            out.write(chunk);standalone.update(chunk);blob.update(chunk)
            left-=len(chunk)
        tail=src.read()
        assert tail[-4:]==bytes.fromhex('00040400')
        blob.update(tail)
        out.write(tail[-4:]);standalone.update(tail[-4:])
        assert blob.hexdigest()=='8936005dea8c5ae6ae47326fecbb359b7628c4e389bd63ab8ff91ac947d2b744'
        assert standalone.hexdigest()=='bfd8e07701a3954c8c73a59f1a1883a28dabdc4b4afe05a205bcf2c713ea85c7'
    print('R4_FLASH_MATCH',standalone.hexdigest())
if __name__=='__main__':run(*map(Path,sys.argv[1:]))

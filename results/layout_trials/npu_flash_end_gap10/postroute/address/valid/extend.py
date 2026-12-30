"""Route write-valid data alongside the two write-address ECOs on the original R2."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from plan import lower,upper,Route,patch2
def low_valid():
    # Preserve lower contacts. Use M7 through the gap between adjacent vertical runs.
    return Route('net18656',73413,544005).trace([
        2,patch2,3,544668,4,73212,5,545104,6,69712,7,642896,6,5676,
        5,(-12,-33,12,0),642924,4,5553,3,642915,2,patch2,1],(5553,642915))
def high_valid():
    # Original via accesses at the channel ends. Replace the staircase in between.
    return Route('net21481',5481,913995).trace([
        2,5589,3,914556,4,6396,5,917292,4,5913,3,918108,4,5196,
        5,918608,6,5200,(0,-16,42,16),7,920144,6,15440,7,1006800,6,
        72060,5,1013676,4,73737,3,1015659,2,74313,3,1019835,2,75429,
        3,1020105,2,76977,1],(76977,1020105))
if __name__=='__main__':
    dest=Path(sys.argv[1])
    text=''.join(r.emit() for r in [lower(),upper(),low_valid(),high_valid()])
    if dest.exists():assert dest.read_text()==text
    else:dest.write_text(text)

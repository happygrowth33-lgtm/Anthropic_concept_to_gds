"""Embed verified review data and measured timing for the stand-alone viewer."""
from pathlib import Path
import json,sys
here=Path(__file__).resolve().parent
m=here/'measured'
dest=Path(sys.argv[1])
def read(f):return json.loads((m/f).read_text())
data=read('review.json')
assert read('summary.json')['layout']==data['id']=='a513e062a30b3038'
note='기본 추출에서 SPEF 29,402개 항목은 수정 전후가 같았습니다. 배선 끝의 길이 차이를 별도로 반영한 모델로 타이밍 민감도를 계산하고 있습니다.'
if (m/'timing.json').exists():
    note=read('timing.json')['note_ko']
page=(here/'review.html').read_text().replace('@@DATA@@',json.dumps(data,separators=(',',':')).replace('<','\\u003c')).replace('@@TIMING@@',note)
assert '@@' not in page
dest.write_text(page)


"""Regenerate the three-corner comparison table from the validated routing estimates."""
import json
import csv
from pathlib import Path
import sys

here=Path(__file__).parent
results=json.loads((here/'timing.json').read_text())
with Path(sys.argv[1]).open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f,lineterminator='\n')
    w.writerow(['대상','코너','가이드','전이 위반 수','최대 전이 (ps)','최대 전이 핀','한도 대비 여유 (ps)',
                '공통 셋업 (ps)','홀드 (ps)','공통 셋업 TNS (ps)','전이 한도 (ps)','단계'])
    for corner in ('TT','SS','FF'):
        state=results[corner]
        assert not state['new'] and state['input_hashes_equal_except_guide_db']
        for key,title in [('baseline','기존'),('modified','수정')]:
            v=state[key]
            w.writerow(['HBF_DAT',corner,title,int(v['slew_violations']),v['worst_slew_ps'],v['worst_slew_pin'],
                        v['slew_margin_ps'],v['common_setup_ps'],v['hold_ps'],v['common_setup_tns'],
                        v['slew_limit_ps'],'전역 배선 추정'])

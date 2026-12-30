"""Compare the same OpenROAD corridor for both hbf_dat pre-fill ODBs."""
from pathlib import Path
import sys, json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify import marks, sha


def main(before,after,dest):
    details=json.loads((dest/'detour.json').read_text())
    selected=json.loads((dest.parents[1]/'measured/seventh.json').read_text())
    result={}
    reports=[]
    for tag,location,digest in [('routed',before,selected['trial_odb']),('shorter',after,details['trial_odb'])]:
        lines=(location/'inputs.sha').read_text().splitlines()
        assert lines[0][:64]==digest and lines[1][:64]==sha(dest.parent/'detour-check.tcl')
        log=(location/'run.log').read_text()
        assert log.count('DRC_END')==1 and 'BOX_DBU 98000 91000 105000 279000' in log
        assert log.splitlines()[-1].startswith('finished 0 ')
        rpt=location/'markers.rpt'
        findings=marks(rpt)
        reports.append(findings)
        result[tag]=dict(odb=digest,report=sha(rpt),log=sha(location/'run.log'),count=findings.total(),
                         findings=list(findings.elements()))
    a,b=reports
    result.update(approved=False,box_nm=[98000,91000,105000,279000],added=list((b-a).elements()),
                  removed=list((a-b).elements()),scope='OpenROAD detailed route checks around all new segments only. Does not cover the entire old trace or the entire block.')
    (dest/'detour-drc.json').write_text(json.dumps(result,indent=2)+'\n')
    print('COMPARISON',a.total(),b.total(),len(result['added']))


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))

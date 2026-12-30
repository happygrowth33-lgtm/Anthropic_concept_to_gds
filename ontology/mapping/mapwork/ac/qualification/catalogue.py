"""Source-preserving design decompositions and proposed risk checks."""
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
FILE=HERE/'requirements.psv'
DOCS={'R':'docs/design/hbf_read.md', 'D':'docs/design/hbf_die.md',
      'B':'rtl/hbf/hbf_boot.sv','S':'docs/design/soc.md'}
DOMAINS={'NAND':'N','TSV':'T','SYS':'S'}
ORIGIN={'spec':'HBF 사양','design':'내부 설계 기준','proposal':'추가 제안'}


def items():
    seen=set()
    for line in FILE.read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        if line.startswith('@'):
            domain,family,owner,parents=line[1:].split('|')
            continue
        code,priority,origin,title,refs,impl,anchors,checks,criterion,method,review=line.split('|')
        if code in seen or not re.fullmatch(DOMAINS[domain]+r'\d{2}',code):
            raise ValueError(code)
        seen.add(code)
        citations=[]
        for src in refs.split():
            if src.startswith('p'):
                src='HBF07.'+src
            if re.fullmatch('[RDBS][0-9]+',src):
                src=DOCS[src[0]]+':'+src[1:]
            citations.append(src)
        if origin=='spec' and not any(x.startswith('HBF07.') for x in citations):
            raise ValueError('No OCP citation for '+code)
        assert priority in ('P0','P1','P2') and origin in ORIGIN and criterion and review and method and citations
        yield dict(id=domain.lower()+'/'+code,domain=domain,title=title,priority=priority,
                   origin=origin,owner=owner,family=family,parents=parents.split(),refs=citations,
                   impl=impl,locations=[] if anchors=='–' else anchors.split(),
                   checks=[] if checks=='–' else checks.split(),criterion=criterion,
                   method=method,observation=review)


def git_refs():
    for item in items():
        yield item['id'], item['locations']+[r for r in item['refs'] if ':' in r]

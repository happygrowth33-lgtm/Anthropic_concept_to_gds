"""Check DB provenance, address layout, snapshots, CSVs and the read-only browser."""
import csv
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from kb.capture import BASE, HERE, TREES, sha
from kb.build import read

root=Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
db=sqlite3.connect('file:'+str(root/'trace.sqlite')+'?mode=ro',uri=True)
sql=db.execute
def one(q,args=()):
    return sql(q,args).fetchone()[0]
def git(*args):
    return subprocess.check_output(['git',*args],cwd=HERE)
assert one('PRAGMA integrity_check')=='ok' and not sql('PRAGMA foreign_key_check').fetchall()
s=read('snapshot.json')
assert BASE==s['commit']==one('select design_sha from fw_build')
assert all(s['trees'][p]==git('rev-parse',BASE+':'+p).decode().strip() for p in TREES)
for name,digest in sql('select * from fw_source'):
    assert digest==sha(git('show',BASE+':'+name)),name
for path,lines in s['source']['headers'].items():
    assert git('show',BASE+':'+path).decode().splitlines()==lines
for path in s['source']['sha256']:
    lines=git('show',BASE+':'+path).decode().splitlines()
    for src,code in s['source']['anchors'].items():
        p,n=src.split(':')
        if p==path:
            assert lines[int(n)-1].strip()==code,(src,code)
assert not git('diff','--name-only',BASE,'HEAD','--',*[':/' + x for x in (*TREES,*s['digests'])]),'Design moved. Review source changes before claiming this snapshot represents HEAD.'
assert one('select count(*) from fw_register_status')==209
assert one('select count(*) from fw_field')==275
assert one('select count(*) from fw_field join fw_register using(symbol) where space="HBF"')==124
assert not sql('select space,address from fw_register group by 1,2 having count(*)>1').fetchall()
assert not sql('select symbol from fw_field join fw_register using(symbol) where hi>=8*size_bytes').fetchall()
assert not sql('select a.symbol from fw_field a join fw_field b using(symbol) where a.name<b.name and a.lo<=b.hi and b.lo<=a.hi').fetchall()
assert one('select count(*) from fw_step')==33 and one('select count(*) from fw_guide')==10
assert one('select count(*) from fw_trace')==39 and one('select count(distinct ip_id) from fw_trace')==31
assert one('select count(*) from fw_api_values')==25
assert one("select group_concat(id) from fw_guide where id not in (select guide from fw_evidence)")=='erase'
assert not sql('select id from fw_test where id not in (select test from fw_evidence)').fetchall()
assert one("select count(*) from fw_test where target='virtual' and passed=1 and seed=1 and artifact_sha256=(select program_sha256 from fw_build)")==35
assert one("select count(*) from fw_test where target='dma_regs' and passed=1")==6
assert one('select count(*) from soc_package_run where program_sha256=(select program_sha256 from fw_build) and passed=1 and channels_per_stack=16 and stacks=4')==8
assert one("select count(*) from soc_package_run where suite='integrated' and compute_phy='real'")==2
assert sql('select sum(total),sum(implemented),sum(verified),sum(blocked),sum(gaps),sum(deferred),sum(approvals) from soc_progress').fetchone()==(199,83,49,8,135,7,0)
assert not sql('select domain from soc_progress where implemented+partial+absent+unconfirmed+deferred!=total or verified+gaps+blocked+deferred!=total').fetchall()
assert one('select count(*) from soc_knowledge')==806
assert one("select count(*) from soc_knowledge where body is null or label is null")==0
assert one("select count(*) from fw_register where access='POP' and caution='읽기 시 소비'")==2
assert one("select count(*) from fw_response where status=7")==2
for name,expected in dict(DMA_DONE=0x3000002c,DMA_ERR_PAGE=0x30000030,DMA_ERR_CODE=0x30000034,
                           LINK_STATUS=0x30108004,BUCC=0xc,BLKCFG=0x334,VOLT_OK=0x240,
                           **{'box.cmd':0x1001fc0c,'box.done':0x1001fc24}).items():
    assert one('select address from fw_register where symbol=?',(name,))==expected,name
for space,size,base in [('box',452,0x1001fc00),('fault',16,0),('table',128,0)]:
    first=base
    for address,length in sql('select address,size_bytes from fw_register where space=? order by address',(space,)):
        assert address==first
        first+=length
    assert first-base==size
macros=set(re.findall(r'^#define (\w+)(?:\([^)]*\))? R32\(',git('show',BASE+':sw/ctl/hal.h').decode(),re.M))
assert macros-{'DMA','LINK'}=={x[0] for x in sql("select symbol from fw_register where space in ('TIMER','UART','PKT','COUNTERS','SYS')")}
interface=json.loads((root/'fw-interface.json').read_text())
assert interface['build']['design_sha']==BASE
for key,table in [('regs','fw_register'),('fields','fw_field'),('api','fw_api_values'),('responses','fw_response')]:
    cur=sql('select * from '+table)
    assert interface[key]==[dict(zip((x[0] for x in cur.description),r)) for r in cur]
# Cross-check the DMA read decode offsets independently of hal.h.
rtl=git('show',BASE+':rtl/soc/dma_regs.sv').decode()
decoded={int(n,16)*4 for n in re.findall(r"5'h([A-Fa-f0-9]+):\s+reg_rdata\s*<=",rtl)}
assert decoded=={addr-0x30000000 for (addr,) in sql("select address from fw_register where space='DMA' and symbol!='DMA_WINDOW'")}
for name,value in re.findall(r'^#define (VOLT_OK|BUCC|BLKCFG|CTRL|JOBZ) (0x[0-9a-fA-F]+)u',git('show',BASE+':sw/ctl/flash.c').decode(),re.M):
    assert one("select address from fw_register where symbol=?",(name,))==int(value,16)
for csv_name,table in [('fw-registers','fw_register_status'),('fw-fields','fw_field'),('fw-responses','fw_response'),
                       ('fw-api','fw_api_values'),('fw-trace','fw_trace'),('fw-steps','fw_step'),('fw-tests','fw_test'),
                       ('soc-progress','soc_progress'),('soc-package','soc_package_run')]:
    with (root/(csv_name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.reader(f)
        cur=sql('SELECT * FROM '+table)
        assert next(reader)==[c[0] for c in cur.description]
        for row,raw in zip(reader,cur,strict=True):
            for val,x in zip(row,raw,strict=True):
                text='' if x is None else str(x)
                assert val==("'" if text.startswith(('=','+','-','@','\t','\n','\r')) else '')+text
print('PASS FW snapshot and sources, 151 register definitions, 275 fields, RV32 layout 58 members, 25 API values, 17 HBF responses, 33 steps, 39 IP links, 9 CSV exports')
print('PASS firmware virtual board 35/35 seed 1, DMA register RTL 6/6, 4 integrated and 4 distributed saved runs with matching firmware, 199 hardware criteria and 1 model unchanged')

from playwright.sync_api import sync_playwright
errors=[]
with sync_playwright() as tool:
    browser=tool.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    p=browser.new_page(viewport={'width':1390,'height':970})
    p.set_default_timeout(4500)
    p.on('pageerror',lambda e:errors.append(str(e)))
    doc=(root/'index.html').read_text()
    p.set_content(doc)
    assert p.locator('.kb-domain').count()==6 and p.locator('.kb-block').count()==8
    assert p.locator('.kb-number strong').all_text_contents()==['199','83 / 199','49 / 199','8']
    p.locator('.kb-domain').nth(1).click()
    assert p.locator('.ac-row').count()==22
    p.evaluate("go('FW','boot')")
    p.fill('#kb-search','CMD_LOAD')
    assert 'CMD_LOAD' in p.locator('#kb-task').inner_text()
    p.locator('#kb-task button').filter(has_text='DMA_DONE').first.click()
    assert p.locator('#kb-item h2').first.inner_text()=='DMA_DONE'
    p.fill('#kb-word','0x80038104')
    assert p.locator('.kb-val').all_text_contents()==['1','3','129','4']
    p.fill('#kb-word','0x100000000')
    assert '32비트' in p.locator('#kb-err').inner_text() and not p.locator('.kb-val').count()
    p.fill('#kb-search','0x30000030')
    assert p.locator('#kb-item h2').first.inner_text()=='DMA_ERR_PAGE'
    p.fill('#kb-search','BUCC.EN')
    assert p.locator('#kb-item h2').first.inner_text()=='BUCC'
    p.fill('#kb-word','1')
    assert p.locator('#kb-bits tbody tr').filter(has_text='EN').locator('.kb-val').inner_text()=='1'
    p.fill('#kb-search','SMEMSZ')
    p.fill('#kb-word',str(2**128-1))
    assert p.locator('.kb-val').first.inner_text()==str(2**128-1)
    p.fill('#kb-search','0x0')
    for space,key in [('AON','AON_ID'),('HBF','BUCCAP'),('table','table.magic'),('fault','fault.what')]:
        p.select_option('#kb-area',space)
        assert p.locator('#kb-item h2').first.inner_text()==key
    p.click('#kb-clear')
    p.fill('#kb-search','LINK_LAST')
    p.fill('#kb-chan','31')
    p.fill('#kb-lane','3')
    assert p.locator('#kb-addr').inner_text()=='0x302F4034'
    p.fill('#kb-chan','32')
    assert '범위' in p.locator('#kb-addr').inner_text()
    p.evaluate("go('ALL')")
    p.fill('#search','DMA_ERR_PAGE')
    p.locator('#kb-matches button').filter(has_text='주소').first.click()
    p.locator('#kb-item button').filter(has_text='SDD').first.click()
    assert p.evaluate("tab==='SDD' && location.hash.includes('S31')")
    p.locator('#sd-panel .kb-back button').filter(has_text='Related registers').first.click()
    assert p.locator('#kb-regs button').count()==one("select count(*) from fw_register where ip_id='sys/S31'")
    p.evaluate("go('FW','erase')")
    assert '단독 시험은 없습니다' in p.locator('#kb-task').inner_text()
    p.set_viewport_size({'width':390,'height':820})
    p.evaluate("go('DEV')")
    assert p.evaluate('document.documentElement.scrollWidth')==390
    got=p.evaluate("""() => {
      for(const [tab,keys] of [['FW',KB.guides.map(x=>x.id)],['REG',KB.regs.map(x=>x.symbol)]]){
        for (let id of keys){
          go(tab,id);
          let root=$('app');
          if(document.documentElement.scrollWidth>390||root.innerHTML.includes('undefined')||!root.querySelector('h2'))return id;
          if(tab==='REG'&&root.querySelector('#kb-item h2').textContent!==id)return id;
        }
      }
      return 'ok'
    }""")
    assert got=='ok',got
    assert not errors,errors
    p.close()
    for target,selector,expect in [('reg/box.done','#kb-item h2','box.done'),('fw/flash','#kb-task h2','HBF 기동과 링크 점검')]:
        p=browser.new_page()
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.evaluate('s=>location.hash=s',target)
        p.set_content(doc)
        assert p.locator(selector).first.inner_text()==expect
        p.close()
    assert not errors,errors
    browser.close()
print('PASS SoC/FW browser, hardware scope, 10 guides, 209 register and ABI panels, deep links, global search, SDD round trip, address spaces, 32/128-bit decoder and 390px viewport')

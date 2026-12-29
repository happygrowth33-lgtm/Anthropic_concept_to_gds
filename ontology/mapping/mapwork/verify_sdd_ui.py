"""Offline browser regression for hierarchy navigation, R/W/E and IP review."""
import csv
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys

root=Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
errors=[]
with sync_playwright() as a:
    browser=a.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox'])
    p=browser.new_page(viewport={'width':1380,'height':950},accept_downloads=True)
    p.set_default_timeout(4000)
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.evaluate("location.hash='sdd/E01'")
    p.set_content((root/'index.html').read_text())
    def select(key):
        p.locator('[data-row="'+key+'"]').click()
    def count():
        return p.locator('#sd-list button').count()
    def panel():
        return p.locator('#sd-panel').inner_text()
    def go(key):
        p.evaluate("(k)=>go('SDD',k)",key)
    assert p.locator("html").get_attribute("lang")=="en"
    assert p.evaluate(r"""()=> !/[가-힣]/.test(document.body.innerText)""")
    assert "Sync Status" in p.locator(".sx-panel").inner_text()
    assert "Requirement history" in panel()
    p.locator(".sx-container > summary").click()
    p.locator("[data-sx-search]").fill("sys/S31")
    assert "sys/S31" in p.locator(".sx-list").inner_text()
    p.locator(".sx-container > summary").click()
    assert count()==10 and 'SOC-ERASE' in panel() and 'SS-ER-AUTO' in panel()
    assert 'clause/write_order_2274' in panel() and p.locator('.sd-level').count()==4
    p.locator('[data-via="SS-WR-PROG"]').click()
    assert 'SOC-WRITE' in panel()
    p.locator('[data-node="SOC-WRITE"]').click()
    assert count()==16 and p.locator('#sd-soc').input_value()=='SOC-WRITE'
    p.locator('#sd-clear').click()
    assert count()==200
    assert p.evaluate("""()=>Array.from(document.querySelectorAll('#sd-list .pill'))
        .filter(tag=>!tag.textContent.includes(" ")).every(tag=>tag.offsetHeight<30)""")
    for state in ("required","review","unchanged","covered"):
        p.locator('[data-v8="'+state+'"]').click()
        expected=p.evaluate("(state)=>AC.rows.filter(r=>SD.v8.items[r.id].state===state).length",state)
        assert count()==expected
        assert not expected or "V8" in panel()
    p.locator('#sd-clear').click()
    p.select_option('#sd-ard','ARD-DATA')
    assert count()==41
    p.select_option('#sd-soc','SOC-ERASE')
    assert count()==8
    p.select_option('#sd-sub','SS-ER-SEC')
    assert count()==2
    p.locator('#sd-clear').click()
    p.select_option('#sd-task','Resolve the blocker')
    assert count()==8
    p.locator('#sd-clear').click()
    for key,n in [('finding/own.2',3),('nand/N30',1),('W13',1),('sdd-no-match',0)]:
        p.locator('#sd-q').fill(key)
        assert count()==n,(key,count())
    go("MA-READ-ECC")
    assert p.locator("#ma-select").input_value()=="MA-READ-ECC"
    assert p.locator("#ma-focus [data-ma-ip]").count()==5
    p.locator('#ma-focus [data-ma-ip="need/ecc"]').click()
    assert "6/8 criteria passed" in panel() and "Retest required" in panel()
    assert p.locator('#sd-panel .ma-steps summary').count()==5
    assert p.locator('#sd-panel .ma-steps a[href*="hbf_ecc_dec.sv#L21"]').count()==1
    p.locator("#sd-q").fill("MA-DMA")
    assert count()==1 and "sys/S31" in panel()
    p.locator('#sd-panel [data-ma-plan="MA-DMA"]').first.click()
    assert "Channel DMA recovery" in p.locator("#ma-focus").inner_text()
    p.select_option("#ma-select","MA-PROPOSED-TRAIN")
    assert p.locator("#ma-focus .ma-member").count()==5
    assert p.locator("#ma-focus [data-ma-ip]").count()==0
    go('R11')
    assert count()==13 and 'finding/own.2' in panel() and 'level_kept' in panel()
    p.locator('[data-op="W"]').click()
    assert count()==15 and 'WLAST' in panel() and 'No test' in panel()
    select('W06')
    assert 'SOC-WRITE' in panel()
    p.locator('[data-impact="rtl/hbf/hbf_wr_pln.sv"]').first.click()
    assert count()==6 and 'direct references' in p.locator('#sd-impact').inner_text()
    p.locator('[data-op="E"]').click()
    select('E06')
    assert 'Model results' in panel() and 'Required checks incomplete' in panel()
    p.locator('[data-op="A"]').click()
    assert count()==6 and 'need/admin_erase' in panel()
    with p.expect_download() as dl:
        p.locator('#sd-csv').click()
    with dl.value.path().open(encoding='utf-8-sig') as fp:
        rows=list(csv.DictReader(fp))
    assert len(rows)==6 and rows[0]['Condition ID']=='clause/admin_erase_1586' and not rows[0]['Approval']
    assert all(r["Micro Architecture"] and r["Plan revisions"] and r["Verification ID"]
               and r["PnR targets"] for r in rows)
    p.locator('.sd-level').last.click()
    assert p.locator('[data-key="need/admin_erase"]').count()==1
    p.locator('.ac-decision').get_by_text('SDD 계층과 후속 업무 ↗',exact=True).click()
    assert 'need/admin_erase' in panel()
    assert p.evaluate(r"""()=>AC.rows.every(r=>sdPaths(r.id).every(path=>{
        const panel=document.createElement('div');
        panel.innerHTML=sdReview(r.id,null,path);
        return !/undefined|[가-힣]/.test(panel.textContent)
    }))""")
    assert p.evaluate("""()=>AC.rows.every(r=>{
        const [area,ard,soc,ss,ip,v]=SD.knowledge.paths[r.id];
        const fragment=document.createElement('div');
        fragment.innerHTML=sdKnowledge(r.id);
        const urls=Array.from(fragment.querySelectorAll('a'),x=>x.href);
        const prefix=SD.knowledge.repository+'/blob/'+SD.knowledge.revision+'/wiki/';
        return urls.length===7 && [ard,soc,ss,ip,v].every(k=>urls.includes(prefix+'trace/'+k+'.md'))
            && urls.includes(prefix+'sdd/'+area+'.md#'+ip.toLowerCase());
    })""")
    p.set_viewport_size({'width':390,'height':840})
    for key in ['R11','W06','E06','A01','tsv/T16','npu/R8','ucie/995']:
        go(key)
        assert p.evaluate("document.documentElement.scrollWidth")==390,key
    assert p.evaluate("""()=>{
        for(let t of SD.steps){
            let ip=t.criterion_id,path=sdPaths(ip).find(x=>x[2]===t.subsystem_id);
            let panel=$('sd-panel');
            panel.innerHTML=sdReview(ip,t,path);
            if(/[가-힣]/.test(panel.textContent)||!panel.textContent.includes(t.condition_id)||panel.innerHTML.includes('undefined'))return false;
            for(let d of panel.querySelectorAll('details')) d.open=true;
            if(document.documentElement.scrollWidth!==390)return false;
        }return true
    }""")
    assert not errors,errors
    browser.close()
print('PASS SDD browser, all 200 IP panels, 44 operation details, reverse links, impact analysis, CSV, mobile and deep links')

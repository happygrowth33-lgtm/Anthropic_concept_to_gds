from pathlib import Path
from playwright.sync_api import sync_playwright
import sys
root=Path(sys.argv[1] if len(sys.argv)>1 else 'mapped').resolve()
with sync_playwright() as a:
 b=a.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox'])
 p=b.new_page(viewport={'width':1380,'height':950},accept_downloads=True)
 errs=[]
 p.on('pageerror',lambda x:errs.append(str(x)))
 p.set_content((root/'index.html').read_text())
 print('errors',errs,flush=True)
 print(p.locator('body').inner_text()[:265],flush=True)
 p.screenshot(path='/tmp/map-view.png')
 p.set_default_timeout(4500)
 p.evaluate("go('AC')")
 assert p.locator('.ac-row').count()==200
 assert p.locator('.ac-card strong').all_text_contents()==['60.0%','16.0%','50.0%','0.0%','52.9%','47.1%','56.8%','56.8%','10.7%','10.7%','13.2%','13.2%']
 assert p.evaluate("AC.rows.every(r=>!acDetails(r).includes('undefined'))")
 for dom,n,ok in [('HBF',50,8),('NPU',23,1),('UCIe',17,8),('NAND',44,25),('TSV',28,3),('SYS',38,5)]:
  p.locator('[data-domain="'+dom+'"]').click()
  assert p.locator('.ac-row').count()==n
  p.select_option('#ac-result','pass')
  assert p.locator('.ac-row').count()==ok
 p.locator('#ac-reset').click()
 for origin,n in [('new',110),('spec',28),('design',52),('proposal',30),('previous',90)]:
  p.select_option('#ac-origin',origin)
  assert p.locator('.ac-row').count()==n,origin
 p.select_option('#ac-origin','new')
 for priority in ('P0','P1'):
  p.select_option('#ac-priority',priority)
  assert p.locator('.ac-row').count()==p.evaluate("AC.rows.filter(r=>r.priority==='"+priority+"').length")>0
 p.locator('#ac-reset').click()
 for key,term in [('nand/N30','own.2'),('tsv/T11','32+1'),('tsv/T03','vertical'),('sys/S31','링크 손실')]:
  p.locator('#ac-find').fill(key)
  assert p.locator('.ac-row').count()==1,key
  assert term in p.locator('.ac-decision').inner_text(),key
 p.locator('#ac-find').fill('hbf_link_give.sv')
 assert p.locator('.ac-row').count()==1
 assert p.locator('.ac-decision .ac-proof').first.inner_text()
 assert p.locator('.ac-proof').count()==6
 p.locator('#ac-find').fill('npu/R8')
 assert '0.7008' in p.locator('.ac-decision').inner_text()
 assert p.locator('.ac-proof').count()==6
 p.locator('#ac-find').fill('ucie/995')
 assert 'format6' in p.locator('.ac-decision').inner_text()
 with p.expect_download() as dl_ac:p.locator('#ac-export').click()
 assert dl_ac.value.suggested_filename=='acceptance-1.csv'
 import csv
 data=list(csv.reader(dl_ac.value.path().open(encoding='utf-8-sig')))
 assert len(data)==2 and data[1][0]=='ucie/995' and data[1][data[0].index('검증 판정')]=='충족'
 p.locator('#ac-find').fill('need/ucie')
 p.locator('[data-key="need/ucie"] .ac-decision').wait_for()
 assert 'own.1' in p.locator('[data-key="need/ucie"]').inner_text()
 p.get_by_text('ucie/1064 ↗',exact=True).first.click()
 assert 'test_link_start' in p.locator('.ac-decision').inner_text()
 p.locator('.ac-decision [data-id="need/ucie"]').click()
 p.get_by_text('합격 기준과 재평가 ↗',exact=True).click()
 assert p.locator('[data-key="need/ucie"]').count()==1
 p.evaluate("go('MAP')")
 count=lambda:p.locator('#mc strong').inner_text().replace(',','').strip('건')
 assert count()=='2137'
 assert p.locator('#mrows tbody tr').count()==18
 for id,n in [('added',374),('noAC',106),('focus',14),('revised',260),('non',68),('profile',5),('group',6),('all',2137)]:
  p.locator('[data-preset="'+id+'"]').click();assert int(count())==n,(id,count())
  if id=='group':
   p.screenshot(path='/tmp/map-group.png')
   assert '실행 차단' in p.locator('#mextra').inner_text()
   p.locator('[data-id="compute/group"]').first.click()
   assert '실행 차단' in p.locator('#right').inner_text()
   p.locator('#aresume').click();assert count()=='6'
  if id=='profile':
   assert '시험 없음' in p.locator('#mrows').text_content();assert 'FLEX' in p.locator('#mrows').inner_text();p.screenshot(path='/tmp/map-profile.png')
 p.locator('#mshow').select_option('three');assert count()=='1600'
 p.locator('#mshow').select_option('lacking');assert count()=='537'
 p.locator('#mshow').select_option('')
 p.locator('#mdom').select_option('HBF')
 assert count()=='1223'
 p.locator('#mchange').select_option('added')
 assert count()=='249'
 p.locator('#mforward').click()
 p.locator('[data-preset="all"]').click()
 p.locator('#msearch').fill('SOC.L146.3');assert count()=='1'
 p.locator('#msearch').fill('test_tags.py');assert count()=='6'
 p.locator('#msearch').fill('HBF07.p015.b05.s01');assert count()=='1'
 p.locator('#mrows [data-id="need/read_sizes"]').first.click();assert 'hbf_rd_port.sv' in p.locator('#right').text_content()
 p.locator('#atarget').click()
 print('related reads',count())
 p.evaluate("go('HBF')")
 assert p.locator('.entry').count()==50
 p.get_by_text('변경 12건 보기').click();assert p.locator('.entry').count()==12
 p.evaluate("go('INV')");p.get_by_text('HBF §6 프로파일 5개').click()
 assert p.locator('.review tbody tr').count()==5
 p.get_by_text('NPU 조건 79개').click();assert p.locator('#invn b').inner_text()=='79'
 p.evaluate("go('NPU','npu/R3')")
 assert p.locator('.entry').count()==23
 p.locator('.path button').first.click()
 print('Views',p.evaluate("""()=>{let a=[];for(let m of Object.keys(names)){go(m);a.push(m)}for(let c of V){cur=c.id;draw()};return a}"""))
 p.evaluate("go('OPS')")
 with p.expect_download() as dl:p.locator('#download').click()
 print('download',dl.value.suggested_filename)
 p.set_viewport_size({'width':390,'height':810})
 for k in ['AC','MAP','TOPIC','INV','HBF','NPU','OPS','RULE','PKG','GOAL']:
  p.evaluate("go('"+k+"')")
  width=p.evaluate("document.documentElement.scrollWidth")
  if k=='MAP':p.screenshot(path='/tmp/map-small.png')
  print(k,width);assert width==390,k
 for key in ('ucie/995','need/mmio','npu/R8','nand/N30','tsv/T11','sys/S31'):
  p.evaluate("go('AC','"+key+"')")
  p.locator('.ac-decision').wait_for()
  assert p.evaluate("document.documentElement.scrollWidth")==390,key
 p=a_page=b.new_page();p.evaluate("location.hash='SOC.L146.3'");p.set_default_timeout(3000);p.set_content((root/'index.html').read_text())
 assert count()=='1'
 print('PASS browser, 200 decisions, scopes, filtered CSV, reverse links, existing views, mobile layout and download',errs);assert not errs
 b.close()

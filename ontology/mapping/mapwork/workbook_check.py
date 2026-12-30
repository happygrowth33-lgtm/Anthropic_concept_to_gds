from zipfile import ZipFile
from xml.etree import ElementTree as E
from pathlib import Path
import sys,csv
p=Path(sys.argv[1])
rows=list(csv.DictReader((p/'mapping.csv').open(encoding='utf-8-sig',newline='')))
n='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
with ZipFile(sys.argv[2]) as f:
 strings=[''.join(t.text or ''for t in x.iter(n+'t'))for x in E.fromstring(f.read('xl/sharedStrings.xml'))]
 def data(sheet):
  for cell in E.fromstring(f.read('xl/worksheets/sheet%d.xml'%sheet)).iter(n+'c'):
   v=cell.find(n+'v')
   if v is not None and v.text is not None:
    yield cell.get('r'),strings[int(v.text)]if cell.get('t')=='s' else v.text
 t=dict(data(1));s=dict(data(2))
 assert [int(t['H'+str(i)])for i in range(13,19)]==[374,260,431,79,993,0]
 assert len(rows)==2137
 for j,r in enumerate(rows,6):
  for col,key in zip('BCDFJKLNO',['후보 ID','분야','변경 유형','주 대상 ID','검토 및 검증 방법','분류','주 대상 이름','담당 제안','기존 주 대상']):
   assert s.get(col+str(j),'')==r[key], (j,col,key,s.get(col+str(j)),r[key])
  assert s['G'+str(j)]=='미검토'
  assert s['P'+str(j)]==(' · '.join(label for flag,label in zip(r['연결 파일 유형 RTL·점검·결과'],['RTL','점검','결과']) if flag=='Y') or '자료 미연결')
  if r['확인 내용']:assert r['확인 내용']in s['Q'+str(j)]
 assert sum(s.get('Q'+str(i),'')!=''for i in range(6,2143))==14
print('PASS workbook: all 2137 IDs, domains, revisions, targets, methods, classes, previous targets, file flags, review defaults, and 14 observations match the CSV.')

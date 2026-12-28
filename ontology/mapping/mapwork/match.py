from check import *
import unicodedata,re
def norm(s):
 return ''.join(c for c in unicodedata.normalize("NFKC",s).casefold() if c.isalnum())
def calc():
 page=1; pages=collections.defaultdict(str); lns=collections.defaultdict(list); starts=collections.defaultdict(list)
 for i,t in enumerate((base/'sources/spec.txt').read_text().split('\n'),1):
  page+=t.count('\f')
  q=norm(t);pages[page]+=q;lns[page]+=[i]*len(q)
 for h in con.execute("select * from hbf_clause join spec_locator using(clause_id)"):
  starts[h['page']].append(dict(h))
 links={}; t=route();preset={blank[i-1]['id']:x[0][0] for i,x in t.items()}
 for r in data:
  p=r['page']
  if not p:continue
  s=norm(r['text']);raw=pages[p];j=raw.find(s)
  if j<0 or len(s)<8 or raw.find(s,j+1)>=0:continue
  a=lns[p][j];b=lns[p][j+len(s)-1]
  hs=[q for q in starts[p]if a<=q['raw_text_line']<=b]
  if p==78 and a in range(3367,3372):hs=[q for q in starts[p] if q['raw_text_line']==3366]
  links[r['id']]=(a,b,hs)
  if __name__=='__main__' and hs and (r['proposed_parent'] or preset.get(r['id']))not in {x['requirement_id']for x in hs}:
   print(r['id'][6:],r['proposed_parent'] or preset.get(r['id']), '=>',','.join(set(x['requirement_id'] for x in hs)),r['text'][:70])
 return links
if __name__=='__main__':
 u=calc()
 print(len(u),sum(bool(r[2])for r in u.values()),len({h['clause_id']for r in u.values() for h in r[2]}))
 print([(k,v[0],len(v[2])) for k,v in u.items() if k.startswith('HBF07.p078')])

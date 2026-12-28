from explore import *
def route():
 out={}
 for line in (base/'mapwork/routing.txt').read_text().splitlines():
  if not line or line.startswith('#'):continue
  ranges,ids,k,role,goal=line.split('|')
  for r in ranges.split(','):
   z=list(map(int,r.split('-')))
   for i in range(z[0],z[-1]+1):
    if i in out: print('duplicate',i,out[i],ids)
    out[i]=(ids.split(),k,role,goal)
 return out
if __name__=='__main__':
 t=route()
 print('N,missing',len(t),set(range(1,375))-t.keys())
 old={x['id']for x in con.execute('select id from trace')}
 print('New targets',sorted({y for x in t.values() for y in x[0]}-old))
 print(collections.Counter(x[1] for x in t.values()))
 print(collections.Counter((blank[i-1]['domain'],x[0][0] in old)for i,x in t.items()))
 print(data[0]); print(data[-1]); print(dict(con.execute('select * from hbf_clause limit 1').fetchone()))
 print([tuple(x) for x in con.execute('select domain,mapping,count(*) from review_queue group by domain,mapping')])

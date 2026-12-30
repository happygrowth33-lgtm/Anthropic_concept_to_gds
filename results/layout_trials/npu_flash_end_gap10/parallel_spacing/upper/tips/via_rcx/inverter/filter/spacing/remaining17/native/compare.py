"""Compare matched OpenRCX nets and segment sums; individual segment sums are not end-to-end path resistance."""
from pathlib import Path
from collections import Counter
from decimal import Decimal
import sys,json,hashlib,csv
sys.path.insert(0,str(Path(__file__).resolve().parent.parents[7]/'extracted'))
from spef import spef
from grid import sha
if not __debug__:raise RuntimeError('Enable assertions')
def resistance_sum(block):
    assert block[-1]==b'*END\n'
    if b'*RES\n' not in block:return Decimal(0)
    rows=block[block.index(b'*RES\n')+1:-1]
    assert all(len(x.split())==4 for x in rows)
    return sum((Decimal(x.split()[-1].decode()) for x in rows),Decimal(0))
def mapping(path):
    h=hashlib.sha256()
    count=0
    with path.open("rb") as f:
        for x in f:
            if x.startswith(b"*NAME_MAP"):break
        for x in f:
            if x.startswith(b"*PORTS"):break
            if x.strip():
                count+=1
                h.update(x)
    assert count==388189
    return h.hexdigest()
def evaluate(before,after,routes,dest):
    info=json.loads(routes.read_text())
    changes=info['changed']
    assert len(changes)==76 and info['nets']==29430 and info['operations']==923
    assert [sha(p/'6_final.def') for p in (before,after)]==[info['before'],info['after']]
    assert sha(before/'6_final.v')==sha(after/'6_final.v')
    inputs=[p/'6_final.spef' for p in (before,after)]
    identity=[sha(s) for s in inputs]
    assert identity[0]=='c894a2cba002b8a2b2b5ff5a5f9309c90b0ba770be2afa4f7dd227fcaca8bda6'
    map_hash=mapping(inputs[0]);assert mapping(inputs[1])==map_hash
    reordered=0
    signatures=[hashlib.sha256() for p in inputs]
    rows=[];seen=set();distances=Counter()
    table={group:Counter() for group in ['all','edited','stacked','other_edited','unmodified']}
    for x,y in zip(*(spef(p,d) for p,d in zip(inputs,signatures)),strict=True):
        name,old,b=x
        n,new,a=y
        assert name==n and n not in seen
        seen.add(n)
        length=delta=0
        if name in changes:
            r=changes[n]
            u,v,h=r['via12']
            old_m2,new_m2=r['m2_length_nm']
            length=abs(v-u);delta=new_m2-old_m2
            distances[(length,old_m2==0)]+=1
            assert length in (9,18) and abs(delta)==length
            kind='stacked' if old_m2==0 else 'other_edited'
            tags=['all','edited',kind]
        else:
            kind='unmodified';tags=['all',kind];old_m2=new_m2=''
        diff=a!=b
        if diff or name in changes:
            # OpenRCX can reorder the pin list when it renumbers internal nodes.
            conn_a,conn_b=[q[q.index(b'*CONN\n')+1:q.index(b'*CAP\n')] for q in (a,b)]
            assert Counter(conn_a)==Counter(conn_b),name
            reordered+=int(conn_a!=conn_b)
            r0,r1=resistance_sum(b),resistance_sum(a)
            rows.append([name,kind,length,old_m2,new_m2,old,new,new-old,r0,r1,r1-r0,int(diff)])
        else:r0=r1=0
        for tag in tags:
            q=table[tag]
            q['nets']+=1;q['record_changed']+=int(diff)
            q['cap_changed']+=int(old!=new);q['cap_increased']+=int(new>old)
            q['cap_decreased']+=int(new<old)
            q['sum_res_changed']+=int(r0!=r1);q['sum_res_increased']+=int(r1>r0)
            q['sum_res_decreased']+=int(r1<r0)
            q['delta_cap_fF']+=new-old;q['sum_delta_res_ohm']+=r1-r0
            q['max_abs_delta_cap_fF']=max(abs(new-old),q['max_abs_delta_cap_fF'])
            q['max_abs_sum_delta_res_ohm']=max(abs(r1-r0),q['max_abs_sum_delta_res_ohm'])
    assert len(seen)==29402 and set(changes)<=seen
    assert distances=={(9,True):9,(9,False):18,(18,True):11,(18,False):38}
    assert table['stacked']['nets']==20 and table['other_edited']['nets']==56
    with (dest/'nets.csv').open('w',newline='') as fd:
        w=csv.writer(fd);w.writerow('net group via_displacement_nm m2_before_nm m2_after_nm before_fF after_fF delta_fF segment_sum_before_ohm segment_sum_after_ohm delta_segment_sum_ohm record_changed'.split())
        w.writerows(rows)
    result=dict(before='I126',after='R3',def_sha256=info['after'],spef_sha256=identity,date_free_hashes=[h.hexdigest() for h in signatures],
                nets=29402,name_map_sha256=map_hash,all_connections_match=True,net_pin_order_changes=reordered,clock_edits=0,per_group=table,approved=False)
    (dest/'rc.json').write_text(json.dumps(result,indent=1,default=str)+'\n')
    for k,v in table.items():print(k,v['nets'],v['cap_changed'],v['sum_res_changed'],v['delta_cap_fF'],v['sum_delta_res_ohm'])
if __name__=='__main__':evaluate(*map(Path,sys.argv[1:]))

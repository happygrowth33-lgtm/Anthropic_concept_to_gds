"""Reserve sites for previously unassigned TT endpoints in merged filler spans."""
from survey import survey,root
import collections,sys,csv,json,numpy as np
def spans_in(df,tt,lef,ram):
    return survey(df,tt,lef,ram)
def group(rows):
    groups=collections.defaultdict(list)
    for r in rows:groups[r['net']].append(r)
    assert len(groups)==312
    for net,items in groups.items():
        if len(items)>1 and items[0]['terminals']==3:
            assert len(items)==2
            yield items
        else:
            for v in items:yield [v]
def select(items,spans,width,extra,capacity=63):
    # A candidate's centre must fit all endpoint diamonds. Convert to allowed
    # intervals of cell origin for each row, then round inwards to the site grid.
    x0,y0=items[0]['sx'],items[0]['sy']
    x1,y1=items[0]['x'],items[0]['y']
    lo,hi,row=spans[:,:3].T
    y=row+135
    left=lo+width//2;right=hi-width//2
    dy0=abs(y-y0)
    for u in items:
        x2,y2=u['x'],u['y']
        length=u['distance']
        dy=abs(y-y2)
        bound=length*capacity//100
        slack=(length+extra-dy0-dy-abs(x2-x0))//2
        left=np.maximum(np.maximum(left,x0-bound+dy0),np.maximum(x2-bound+dy,min(x0,x2)-slack))
        right=np.minimum(np.minimum(right,x0+bound-dy0),np.minimum(x2+bound-dy,max(x0,x2)+slack))
        left[slack<0]=10**8
    left=((left-width//2+53)//54)*54
    right=((right-width//2)//54)*54
    eligible=np.flatnonzero(left<=right)
    if eligible.size==0:return None
    i=eligible
    b=(x0+x1+np.sign(x1-x0)*(abs(y[i]-y1)-dy0[i]))//2
    b=np.clip(b,min(x0,x1),max(x0,x1))
    p=np.clip(((b-width//2+27)//54)*54,left[i],right[i])
    one=abs(p+width//2-x0)+dy0[i]
    largest=one.copy();det=np.zeros_like(one)
    for u in items:
        second=abs(p+width//2-u['x'])+abs(y[i]-u['y'])
        largest=np.maximum(largest,second)
        det=np.maximum(det,one+second-u['distance'])
    k=np.argmin(largest+det)
    return int(i[k]),int(p[k]),int(largest[k]),int(det[k])
def run(rows,raw):
    n=len(raw)
    spans=np.zeros((n+len(rows),4),dtype=np.int32)
    for i,(l,h,y,o) in enumerate(raw):spans[i,:]=l,h,y,int(o=='FS')
    left=list(group(rows));done=[]
    # Exhaust short detours first. Later trials widen the geometry window only.
    # The electrical test remains 320 ps for every pin.
    for extra,capacity in [(12000,63),(24000,63),(36000,63),(48000,63),(62000,67),(70000,69)]:
        for width,drive in [(540,'BUFx6f'),(432,'BUFx5'),(378,'BUFx4')]:
            retry=[]
            for groupitems in left:
                item=groupitems[0]
                m=select(groupitems,spans[:n],width,extra,capacity)
                if not m:
                    retry.append(groupitems);continue
                i,x,maxleg,detour=m
                l,r,y,o=map(int,spans[i])
                assert x>=l and x+width<=r and x%54==0 and y%270==0
                spans[i,1]=x
                spans[n,:]=x+width,r,y,o
                n+=1
                for a in groupitems:
                    d0=abs(x+width//2-a['sx'])+abs(y+135-a['sy'])
                    d1=abs(x+width//2-a['x'])+abs(y+135-a['y'])
                    assert max(d0,d1)*100<=capacity*a['distance'] and d0+d1<=a['distance']+extra
                done.append(dict(driver=item['driver'],port=item['source_pin'],net=item['net'],loads=','.join(v['pin'] for v in groupitems),
                    terminals=item['terminals'],master=drive+'_ASAP7_75t_R',x=x,y=y,orientation=('N','FS')[o],max_slew_ps=max(v['slew'] for v in groupitems),
                    max_leg_nm=maxleg,extra_nm=detour,limit_nm=extra,leg_percent_limit=capacity))
            print(extra,drive,'reserved',len(done),'remain',len(retry),flush=True)
            left=retry
    return done,left
if __name__=='__main__':
    rows,raw=spans_in(*sys.argv[1:])
    done,left=run(rows,raw)
    with (root/'candidate.tsv').open('w') as f:
        w=csv.DictWriter(f,delimiter='\t',fieldnames=list(done[0]),lineterminator='\n')
        w.writeheader();w.writerows(done)
    remain=[u for items in left for u in items]
    obj={'original_unassigned':len(rows),'new_cells':len(done),'new_nets':len({u['net'] for u in done}),'new_loads':sum(1+u['loads'].count(',') for u in done),'still_unassigned':len(remain),'unassigned':remain,
        'limits':dict(collections.Counter(u['limit_nm'] for u in done)),'masters':dict(collections.Counter(u['master'] for u in done))}
    (root/'coverage.json').write_text(json.dumps(obj,indent=2)+'\n')
    print(len(done),len(remain))

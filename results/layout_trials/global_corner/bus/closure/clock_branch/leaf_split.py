"""Insert one local repeater on the final unbranched M6 span of each slow SRAM leaf."""
from branch import *
from balance import lower_guide
from collections import defaultdict

def option(free,mx,idx,source,model):
    size,px,py={'6f':(10,39,412),'8':(12,42,484),'4':(7,36,302)}[model]
    _,_,_,_,start,y,u,v=source
    end=u-PITCH
    choices=[]
    for j in range(y//270-1,v//270+1):
        if not y<=j*270+135<v:continue
        for k in range(start//54,end//54):
            if not free[j,k:k+size].all():continue
            if free[j,k-1] and not free[j,k-2] or free[j,k+size] and not free[j,k+size+1]:continue
            x=k*54
            if idx==1:
                a,b=x+px,x+py
                o='MX' if mx[j,k] else 'R0'
            else:
                a,b=x+size*54-px,x+size*54-py
                o='R180' if mx[j,k] else 'MY'
            aa,bb=(z//PITCH*PITCH for z in (a,b))
            if abs(aa-bb)!=PITCH or min(aa,bb)<=start or max(aa,bb)>=end:continue
            dist=min(a-aa,b-bb,aa+PITCH-a,bb+PITCH-b)
            if dist<88:continue
            choices.append((abs((a+b)//2-(181800 if idx==1 else 235000))-dist,x,j*270,o,aa,bb))
    assert choices,(idx,model)
    return min(choices)[1:]
def pin(x,y):
    return [access_at(x,y)]+[lower_guide((x,y,i),(x,y,i+1)) for i in range(2,6)]
def component(rows,anchor):
    def edge(t):
        a,b,_,_,x,y,u,v=t
        return (x,y,int(a[1])),(u-PITCH,v-PITCH,int(b[1]))
    graph=defaultdict(set)
    for r in rows:
        a,b=edge(r);graph[a].add(b);graph[b].add(a)
    seen=set();todo=[anchor]
    while todo:
        p=todo.pop()
        if p in seen:continue
        seen.add(p);todo+=list(graph[p]-seen)
    return [r for r in rows if edge(r)[0] in seen]
def test(rows):
    ends=[(t[6]-PITCH,t[5],int(t[0][1])) for t in taps(rows)]
    check(rows,ends)
def create(work,bus,prior,base,q,model):
    previous=base/'ram/shift'
    assert 'RAM_TOTAL 31 2' in (previous/'TT.ram.log').read_text()
    assert 'EST-0026' not in (previous/'TT.ram.log').read_text()
    old=groups(previous/'ram_guides.tsv')
    grid=floorplan(work/'inventory',work/'upper')
    parent=base/'b2_179_22'
    room=room_for_bus(bus,prior)
    for step in (work/'balanced',work/'slew',work/'upper',parent,previous):
        for filename,sign in [('original',1),('trial',-1)]:
            for g in groups(step/(filename+'.tsv')).values():adjust(room,g,sign)
    assert room.min()>=0
    orig={};new={};moves=[]
    for i,x0,x1,y,name in [(1,173280,184680,107730,r'lane\[3\].u_f.m.col\[0\].u_ram'),
                           (2,214890,251940,91770,r'lane\[3\].u_f.m.col\[2\].u_ram')]:
        key=f'clknet_leaf_{i}_clk'
        out=f'clk_sram_leg_{i}'
        orig[key]=old[key]
        test(old[key])
        main=lower_guide((x0,y,6),(x1,y,6))
        assert main in old[key]
        rest=[t for t in old[key] if t!=main]
        start,end=(x0,x1) if i==1 else (x1,x0)
        x,sy,o,a,b=option(*grid,i,main,model)
        new[key]=component(rest,(start,y,6))+[lower_guide((start,y,6),(a,y,6))]+pin(a,y)
        new[out]=component(rest,(end,y,6))+[lower_guide((end,y,6),(b,y,6))]+pin(b,y)
        assert len(new[key])+len(new[out])==len(old[key])+11
        assert len(taps(new[out]))==2 and sorted(taps(new[key])+taps(new[out]))==sorted(taps(old[key])+[access_at(a,y),access_at(b,y)])
        test(new[key]);test(new[out])
        moves.append([key,out,name,f'clk_sram_buf_{i}',f'BUFx{model}_ASAP7_75t_R',x,sy,o,a,b,y])
    used=all_edges(orig,room.shape)
    assert np.all(used>=all_edges(new,room.shape))
    cost=all_measure(new,used,room)
    write_plan(q,orig,new,dict(source=sha(parent/'short.odb'),cost=cost,changes=moves))
    (q/'add.tsv').write_text(''.join('\t'.join(map(str,r))+'\n' for r in moves))
    for row in moves:print(*row[3:])
if __name__=='__main__':
    work,bus,prior,base=map(Path,sys.argv[1:5])
    for model in sys.argv[5:]:create(work,bus,prior,base,base/'ram'/('split'+model),model)

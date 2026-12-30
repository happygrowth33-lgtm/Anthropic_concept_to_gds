"""Re-evaluate metal shape and spacing rules on an isolated routing slice.
The original die grid and 2 um halo are retained. Results exclude macros.
"""
import drc_asap7 as deck
import mdrc
import json
import sys
from collections import Counter

def main(gds,dest):
    deck.start(gds)
    assert abs(deck.DBU-.00025)<1e-12 and deck.WINDOW==30 and deck.MARGIN==2
    assert mdrc.E.gds_top().decode()=='npu_flash_end'
    xs=[649728*4*i//22 for i in range(22)]+[649728*4+1]
    ys=[1096000*4]+[1346544*4*i//45 for i in range(37,45)]+[1346544*4+1]
    values=[]
    n=0
    codes=set()
    for y,t in zip(ys,ys[1:]):
        for x,r in zip(xs,xs[1:]):
            n+=1
            def out(layer,rule):
                if not rule.startswith(('M4.','M5.')):return
                codes.add(rule)
                for _,_,box in deck.markers(layer):
                    u,v,a,b=box
                    if 2*x<=u+a<2*r and 2*y<=v+b<2*t:values.append((rule,*box))
            d=mdrc.Deck(deck.DBU,(x-8000,y-8000,r+8000,t+8000),on_output=out,only={40,50})
            deck.RULES[0].drc(d)
    print('METAL_CHECK',n,len(codes),len(values),dict(Counter(v[0] for v in values)),flush=True)
    with open(dest,'x') as fp:
        json.dump(dict(markers=sorted(values),rules=sorted(codes),windows=n,min_y_nm=1096000,max_y_nm=1346544),fp)
if __name__=='__main__':main(*sys.argv[1:])

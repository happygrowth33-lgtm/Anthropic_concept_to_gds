"""Place stronger drivers only in legal free sites, keeping the same orientations."""
from pathlib import Path
import csv,sys
root,dest=map(Path,sys.argv[1:])
def rows(path):
 with path.open() as f:yield from csv.reader(f,delimiter='\t')
mov={v[0]:(int(v[3]),int(v[4])) for v in list(rows(dest/'gather_moves.tsv'))[1:]}
base={'place16793':12,'place16796':12,'place16799':6,'rebuffer21410':6}
for mode in ['critical','six','boost','boost6']:
 selected=base.copy()
 if mode in ('boost','boost6'):selected['place15037']=12 if mode=='boost' else 6
 if mode=='boost6':selected['rebuffer21721']=6
 slots={}
 orientations={}
 for x,y,X,Y,o,width in rows(root/'rows.tsv'):
    x,y,X,Y,width=map(int,(x,y,X,Y,width))
    if y<54000:continue
    orientations[y]=o
    a=slots.setdefault(y,bytearray(12000))
    a[x//54:X//54]=bytes([1])*((X-x)//54)
 cells={}
 for i,m,x,y,X,Y,o,fixed in rows(root/'cells.tsv'):
    x,y,X,Y=map(int,(x,y,X,Y))
    if i in mov:
      a,b=mov[i];X,Y=a+X-x,b+Y-y;x,y=a,b
    if i in selected:
      assert m=='BUFx3_ASAP7_75t_R' and fixed=='0' and X-x==324
      cells[i]=(x,y,o)
    if y in slots and Y-y==270:
      slots[y][x//54:X//54]=bytes((X-x)//54)
    elif Y-y>270:
      for ry in slots:
        if y<=ry<Y:slots[ry][x//54:X//54]=bytes((X-x)//54)
 assert set(cells)==set(selected)
 output=[]
 for i,k in selected.items():
    if mode=='six':k=6
    old_x,old_y,o=cells[i]
    width={12:18,6:10}[k]
    slots[old_y][old_x//54:old_x//54+6]=b'\1'*6
    choices=[]
    for y in slots:
      if abs(y-old_y)>10000 or orientations[y]!=o:continue
      for j in range(old_x//54-190,old_x//54+191):
        if slots[y][j-1:j+width+1]!=b'\1'*(width+2):continue
        dx=abs(j*54+27*width-old_x-162)
        dy=abs(y-old_y)
        choices.append((dx+dy,dy,j,y))
    assert choices,i
    dist,_,j,ny=min(choices)
    assert dist<10000,(dist,i)
    slots[ny][j:j+width]=bytes(width)
    output.append([i,old_x,old_y,j*54,ny,o,f'BUFx{k}f_ASAP7_75t_R',dist])
 with (dest/('buffers_'+mode+'.tsv')).open('w',newline='') as f:
    w=csv.writer(f,delimiter='\t',lineterminator='\n')
    w.writerow(['instance','original_x','original_y','x','y','orient','master','center_distance_nm'])
    w.writerows(output)
 print(mode, [(v[0],v[-1]) for v in output])

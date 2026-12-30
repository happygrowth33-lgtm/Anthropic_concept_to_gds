/* Keep every complete GDS element touching either full-width flash band.
   The child-first pass computes extents BEFORE filtering. The adapter uses
   its actual R0 position. The channel and strip are retained separately.
   Based on inverter/filter/power/clip.c. */
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef NDEBUG
#error Enable assertions
#endif

typedef struct { int x,y,u,v; } Box;
static const Box empty = {INT_MAX,INT_MAX,INT_MIN,INT_MIN};
/* Larger than the union of the test cores plus their 2 um halos. */
static int keep(Box b) {return b.y<=5500*4 || b.v>=1339000*4;}
typedef struct {
    char name[160];
    Box b;
    long first,last;
    int macro;
} Cell;
static Cell cells[256];
static int used;
static int32_t i4(const uint8_t *p) {
    return ((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];
}
static double real8(const uint8_t *p) {
    double m=0;
    for(int i=1;i<=7;++i) m=m*256+p[i];
    return (p[0]&128?-1:1)*ldexp(m,4*((p[0]&127)-64)-56);
}
static void point(Box *b,int x,int y) {
    if(x<b->x) b->x=x;
    if(y<b->y) b->y=y;
    if(x>b->u) b->u=x;
    if(y>b->v) b->v=y;
}
static Cell *lookup(const char *name) {
    for(int k=used-1;k>=0;--k)
        if(!strcmp(cells[k].name,name))return &cells[k];
    return NULL;
}
static void copy(FILE *in,FILE *out,long a,long b) {
    unsigned char buf[65536];
    assert(a>=0 && a<b && !fseek(in,a,SEEK_SET));
    while(a<b) {
        size_t n=(size_t)(b-a)<sizeof buf?(size_t)(b-a):sizeof buf;
        assert(fread(buf,1,n,in)==n);
        assert(fwrite(buf,1,n,out)==n);
        a+=(long)n;
    }
}
int main(int argc,char **argv) {
    assert(argc==3);
    FILE *in=fopen(argv[1],"rb"),*view=fopen(argv[1],"rb");
    FILE *out=fopen(argv[2],"wbx");
    assert(in && view && out);
    unsigned char rec[65536];
    int kind=0,mirror=0,rot=0,extra=0,first=1,top=0,done=0;
    int narrow=0,include=0,selected_adapter=0,ram=0,adapter=0,total=0,selected=0,macro_refs=0,refs=0,grid=0;
    Box b=empty;
    Cell *current=NULL,*child=NULL;
    long pos=0,start=0,begin=0,header=0;
    while(fread(rec,1,4,in)==4) {
        int n=(rec[0]<<8)|rec[1], tag=rec[2];
        long a=pos;
        pos+=n;
        assert(n>=4 && n%2==0 && fread(rec+4,1,n-4,in)==(size_t)(n-4));
        rec[n]=0;
        switch(tag) {
        case 3:
            assert(n==20 && fabs(real8(rec+12)*1e6-0.00025)<1e-12);
            grid=1;
            break;
        case 5:
            assert(!top && !current);
            begin=a;
            if(first) {header=begin;first=0;copy(view,out,0,header);}
            break;
        case 6: {
            char *name=(char*)rec+4;
            assert(used<256 && strlen(name)<sizeof cells[0].name);
            assert(!lookup(name));
            current=cells+used++;
            strcpy(current->name,name);
            current->first=begin;
            current->b=empty;
            current->macro=(!strcmp(name,"ucie_adapter_wrap") || !strcmp(name,"npu_rd_lane") || !strcmp(name,"npu_link_host"));
            top=!strcmp(name,"npu_flash_end");
            narrow=!strcmp(name,"ucie_adapter_wrap");
            include=!current->macro || narrow;
            if(include)copy(view,out,begin,pos);
            break;
        }
        case 7:
            assert(!kind && current);
            current->last=pos;
            if(include)copy(view,out,a,pos);
            current=NULL;
            break;
        case 8:case 9:case 10:case 12:case 45:
            assert(!kind && current);
            kind=tag;start=a;mirror=rot=extra=0;child=NULL;b=empty;
            break;
        case 11:case 20:case 21:
            fprintf(stderr,"unsupported type %d\n",tag);
            abort();
        case 15:case 48:case 49:
            assert(n==8);
            if(abs(i4(rec+4))>extra)extra=abs(i4(rec+4));
            break;
        case 16:
            assert((n-4)%8==0);
            for(int i=4;i<n;i+=8)point(&b,i4(rec+i),i4(rec+i+4));
            break;
        case 18:
            assert(kind==10);
            child=lookup((char*)rec+4);
            /* The four SRAMs inside the lane have no cell definition.
               The original deck treats them as empty outlines. Their full
               parent lane also lies outside the projection. */
            if(!child && !strcmp(current->name,"npu_rd_lane") &&
               !strcmp((char*)rec+4,"ram2p_4096x128")) {
                assert(!top);
                ++ram;
                break;
            }
            if(!child && !strcmp(current->name,"ucie_adapter_wrap") &&
               !strcmp((char*)rec+4,"ram2p_64x127")) {
                assert(!top);
                ++adapter;
                break;
            }
            if(!child || !child->last) {
                fprintf(stderr,"Unresolved dependency %s in %s\n",rec+4,current->name);
                abort();
            }
            break;
        case 26:mirror=rec[4]&128;break;
        case 27:if(kind==10)assert(real8(rec+4)==1);break;
        case 28:if(kind==10) {
            double angle=real8(rec+4);
            assert(angle==90*round(angle/90));
            rot=((int)round(angle/90)%4+4)%4;
        }break;
        case 17:
            assert(kind && b.x<=b.u && b.y<=b.v);
            if(kind==10 && child) {
                assert(child && b.x==b.u && b.y==b.v && child->b.x<=child->b.u);
                int tx=b.x,ty=b.y;
                b=empty;
                for(int i=0;i<4;++i) {
                    int x=(i&1)?child->b.x:child->b.u;
                    int y=(i&2)?child->b.y:child->b.v;
                    if(mirror)y=-y;
                    for(int j=0;j<rot;++j) {
                        int tmp=x;x=-y;y=tmp;
                    }
                    point(&b,x+tx,y+ty);
                }
                if(child->macro) {
                    assert(top && (!!keep(b)==!strcmp(child->name,"ucie_adapter_wrap")));
                    if(keep(b))assert(!mirror && !rot && tx==108432*4 && ty==1257984*4);
                    macro_refs++;
                    printf("macro %s %d %d %d %d\n",child->name,b.x,b.y,b.u,b.v);
                }
            } else if(kind==9) {
                /* Conservative path extension, including any custom endcaps. */
                b.x-=2*extra;b.u+=2*extra;b.y-=2*extra;b.v+=2*extra;
            }
            point(&current->b,b.x,b.y);point(&current->b,b.u,b.v);
            if(top) {
                total++;
                if(keep(b)) {
                    copy(view,out,start,pos);
                    selected++;refs+=kind==10;
                }
            }
            else if(narrow){
                assert(include);
                if(b.v+1257984*4>=1339000*4 || b.y+1257984*4<=5500*4){
                    copy(view,out,start,pos);selected_adapter++;
                }
            }else if(include)copy(view,out,start,pos);
            kind=0;
            break;
        case 4:
            assert(top && !kind && !current);
            copy(view,out,a,pos);done=1;
            break;
        default:
            assert(tag==0 || tag==1 || tag==2 || tag==13 || tag==14 || tag==22 ||
                   tag==23 || tag==25 || tag==33 || tag==43 || tag==44 || tag==46);
        }
    }
    assert(!lookup("ram2p_4096x128") && ram==4);
    assert(!lookup("ram2p_64x127") && adapter==16);
    printf("memory outlines in original children: 4 lane, 16 adapter\n");
    printf("preserved %d adapter elements\n",selected_adapter);
    assert(selected_adapter && done && selected && refs && macro_refs==6 && grid);
    printf("preserved %d of %d top elements, including %d references\n",selected,total,refs);
    assert(!fclose(out));
    fclose(in);
    fclose(view);
}

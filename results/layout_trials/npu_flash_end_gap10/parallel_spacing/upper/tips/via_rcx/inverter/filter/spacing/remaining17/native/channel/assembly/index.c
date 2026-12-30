/* Validate GDS record boundaries and enumerate structure references without flattening. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <fcntl.h>
#ifdef NDEBUG
#error enable checks
#endif
static int be16(const unsigned char *v){return v[0]*256+v[1];}
enum {CELLS=400};
typedef struct {char s[256]; long at,to; long refs[CELLS],arrays[CELLS],expanded[CELLS],elements;} Cell;
static Cell cells[CELLS];
static int count=0;
static int id(const unsigned char *v, int n){
 assert(n>0 && n<=255);
 char name[256]={0};
 memcpy(name,v,n);
 assert(strlen(name)==(size_t)n || strlen(name)+1==(size_t)n);
 assert(!strpbrk(name,"\t\n\r"));
 for(int j=0;j<count;++j)if(strcmp(name,cells[j].s)==0)return j;
 assert(count<CELLS);int i=count++;
 strcpy(cells[i].s,name);return i;
}
int main(int argc,char **argv){
 assert(argc==2);
 int f=open(argv[1],O_RDONLY);struct stat st;
 assert(f>=0 && fstat(f,&st)==0);
 long sz=st.st_size;
 const unsigned char *raw=mmap(NULL,sz,PROT_READ,MAP_PRIVATE,f,0);
 assert(raw!=MAP_FAILED);madvise((void*)raw,sz,MADV_SEQUENTIAL);
 long instances=1;int elt=0,child=-1,units=0,kind=0,done=0;
 long start=-1,nrec=0;
 Cell *c=NULL;
 for(long i=0;i<sz;){
  assert(sz-i>=4 && !done);const unsigned char *p=raw+i;
  int n=be16(p),tag=p[2];assert(n>=4 && !(n&1) && i+n<=sz);
  ++nrec;
  switch(tag){
  case 0:assert(i==0);break;
  case 3:
   assert(n==20 && !units++ && !c && p[3]==5);
   printf("U");for(int k=4;k<n;++k)printf("%02x",p[k]);puts("");break;
  case 5:assert(!c && start==-1 && units && n==28);start=i;break;
  case 6:
   assert(!c && start>0 && !elt && p[3]==6 && i==start+28);
   c=&cells[id(p+4,n-4)];assert(!c->at);c->at=start;break;
  case 7:assert(c && start>=0 && !elt && !c->to);c->to=i+n;c=NULL;start=-1;break;
  case 8:case 9:case 10:case 11:case 12:case 45:
   assert(c && !elt && child<0);elt=tag;c->elements++;kind=0;break;
  case 18:assert(c && (elt==10||elt==11) && child<0);child=id(p+4,n-4);break;
  case 19:assert(elt==11 && n==8 && be16(p+4)>0 && be16(p+6)>0);kind=1;instances=((long)be16(p+4))*be16(p+6);break;
  case 17:
   assert(elt && c);
   if(elt==10 || elt==11){assert(child>=0);c->refs[child]++;c->expanded[child]+=instances;instances=1;if(elt==11){assert(kind);c->arrays[child]++;}}
   elt=0;child=-1;break;
  case 4:assert(!c && start==-1 && !elt && n==4 && i+n==sz);done=1;break;
  case 20:case 21:abort();
  }i+=n;
 }
 assert(done && nrec>10 && units==1);
 for(int i=0;i<count;++i){
  const Cell *p=&cells[i];
  printf("C\t%s\t%ld\t%ld\t%ld\n",p->s,p->at,p->to,p->elements);
  for(int j=0;j<count;++j)if(p->refs[j])
   printf("R\t%s\t%s\t%ld\t%ld\t%ld\n",p->s,cells[j].s,p->refs[j],p->arrays[j],p->expanded[j]);
 }
 printf("N\t%ld\n",nrec);
 assert(munmap((void*)raw,sz)==0);assert(close(f)==0);return 0;
}

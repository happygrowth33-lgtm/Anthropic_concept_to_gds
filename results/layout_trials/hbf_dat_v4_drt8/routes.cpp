// Search free track intervals for two-pin replacement paths. All coordinates are nanometres.
// This generates proposals only. Recheck serialized paths using the router on the full ODB.
#include <bits/stdc++.h>
using namespace std;
struct Pt {int l,x,y;};
struct Via {int a,b,x,y;};
struct Interval {int l,p,a,b;vector<int> edges;};
vector<Interval> intervals;
vector<Via> vias;
struct Row { vector<pair<int,int>> block; vector<int> slots; };
map<int,Row> tracks[8];
const int halfWidth[]={0,9,9,9,12,12,16,16};
const int cap[]={0,14,14,17,23,27,27,27};
int edgeExtra=6;
int x0,x1,lowerY,upperY;
void block(int l,int x,int y,int r,int t,int gap=0){
 if(l<2||l>7)return;
 int req=gap?gap:2*halfWidth[l];
 if(l==4 && x==108432 && y==110160)gap=req=120;
 if(l%2){swap(x,y);swap(r,t);}
 for(auto it=tracks[l].lower_bound(y-req+1);it!=tracks[l].end()&&it->first<t+req;++it)
   it->second.block.emplace_back(x-req-edgeExtra,r+req+edgeExtra);
}
int findslot(int l,int p,int a){
 auto &row=tracks[l].at(p).slots;
 auto it=lower_bound(row.begin(),row.end(),a,[](int idx,int q){return intervals[idx].b<q;});
 return (it!=row.end()&&intervals[*it].a<=a)?*it:-1;
}
int locate(Pt q){return q.l%2 ?findslot(q.l,q.x,q.y):findslot(q.l,q.y,q.x);}
int main(int argc,char **argv){
 if(argc!=11)return 9;
 Pt start{atoi(argv[3]),atoi(argv[4]),atoi(argv[5])},end{atoi(argv[6]),atoi(argv[7]),atoi(argv[8])};
 string net=argv[2];int expand=atoi(argv[9]);edgeExtra=atoi(argv[10]);
 x0=106030;x1=112350;
 lowerY=min(start.y,end.y)-expand;upperY=max(start.y,end.y)+expand;
 for(int k=2;k<=7;k++){
   int pitch=k<=3?36:k<=5?48:64;
   if(k==2){
     for(int y=lowerY;y<=upperY;y++)if(y%270>=45&&y%270<=225&&(y%270-45)%36==0)tracks[k][y];
   } else if(k%2==1){
     for(int x=x0;x<=x1;x++)if(x%pitch==pitch/4)tracks[k][x];
   } else for(int y=lowerY;y<=upperY;y++)if(y%pitch==pitch/4)tracks[k][y];
 }
 if(start.l%2==0)tracks[start.l][start.y];
 if(end.l%2==0)tracks[end.l][end.y];
 ifstream in(argv[1]);
 string n,tag,w;int l,x,y,u,v;
 while(in>>n>>l>>x>>y>>u>>v>>tag>>w){
   if(n==net||v<lowerY-100||y>upperY+100)continue;
   if(tag=="-")block(l,x,y,u,v);
   else if(tag=="RECT")block(l,x,y,u,v);
   else if(tag.rfind("VIA",0)==0){
     for(int m=l;m<=l+1;m++){
        int more=cap[m]-halfWidth[m];
        if(m%2)block(m,x,y-more,x,y+more);
        else block(m,x-more,y,x+more,y);
     }
   }
 }
 for(int m=2;m<=4;m++)block(m,108432,110160,209952,274320,(m==4?84:27));
 for(int yy=0;yy<=upperY+500;yy+=270)if(yy>lowerY-500){
   int a=yy%540?106908:106812;
   block(3,a,yy-8,a,yy+8);
   block(4,a-42,yy,a+42,yy,72);
 }
 for(int xx=106812;xx<x1+400;xx+=2160){
   block(5,xx,lowerY,xx,upperY);block(5,xx+96,lowerY,xx+96,upperY);
 }
 for(int yy=2044;yy<=upperY+400;yy+=4320){
   block(6,x0,yy,x1,yy,232);block(6,x0,yy+384,x1,yy+384,232);
 }
 for(int xx=105724;xx<x1+400;xx+=4320){
   block(7,xx,lowerY,xx,upperY,232);block(7,xx+384,lowerY,xx+384,upperY,232);
 }
 for(int m=2;m<=7;m++)for(auto &[p,row]:tracks[m]){
   int a=m%2?lowerY:x0,b=m%2?upperY:x1;
   auto add=[&](int z){
     if(z>=a){row.slots.push_back(intervals.size());intervals.push_back({m,p,a,z,{}});}
   };
   sort(row.block.begin(),row.block.end());
   for(auto [s,e]:row.block){add(min(b,s));a=max(a,e);}
   add(b);
 }
 int a=locate(start),b=locate(end);
 cerr<<net<<" start="<<a<<" end="<<b<<" slots="<<intervals.size()<<"\n";
 if(a<0||b<0)return 2;
 for(int m=2;m<7;m++){
   int h=m+(m%2),j=m+1-(m%2);
   for(auto &[row_y,row]:tracks[h])for(auto &[col_x,col]:tracks[j]){
     int r=findslot(h,row_y,col_x);
     if(r<0)continue;
     int c=findslot(j,col_x,row_y);
     if(c<0)continue;
     intervals[r].edges.push_back(vias.size());intervals[c].edges.push_back(vias.size());
     vias.push_back({r,c,col_x,row_y});
   }
 }
 using Q=tuple<int,int,int,int,int>;
 priority_queue<Q,vector<Q>,greater<Q>> heap;
 heap.emplace(0,a,-1,start.x,start.y);
 vector<int> dist(intervals.size(),INT_MAX),par(intervals.size(),-1);
 while(!heap.empty()){
   auto [cost,node,via,xp,yp]=heap.top();heap.pop();
   if(dist[node]<=cost)continue;
   dist[node]=cost;par[node]=via;
   if(node==b)break;
   for(int key:intervals[node].edges){
     Via q=vias[key];int next=q.a^q.b^node;
     if(dist[next]!=INT_MAX)continue;
     int d=abs(xp-q.x)+abs(yp-q.y);
     if(via!=-1 && d<(intervals[node].l>=6?96:intervals[node].l>=4?80:51))continue;
     int penalty=d<2*halfWidth[intervals[node].l]?1000:0;
     heap.emplace(cost+d+180+penalty,next,key,q.x,q.y);
   }
 }
 if(dist[b]==INT_MAX){cerr<<"unreachable\n";return 3;}
 vector<Pt> path={end};
 for(int k=b;par[k]!=-1;){
   auto q=vias[par[k]];
   path.push_back({intervals[k].l,q.x,q.y});k=q.a^q.b^k;
   path.push_back({intervals[k].l,q.x,q.y});
 }
 path.push_back(start);reverse(path.begin(),path.end());
 for(auto q:path)cout<<q.l<<" "<<q.x<<" "<<q.y<<"\n";
}

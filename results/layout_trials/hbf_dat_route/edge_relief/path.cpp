// A* over preferred GCell edges on M4-M7. Edge capacities are directional.
// Sources are on M4 above fixed M1 access guides. Stop on first tree contact.
#include <algorithm>
#include <cstdint>
#include <queue>
#include <tuple>
#include <vector>
#include <cstdlib>
extern "C" int path(int nx,int ny,const int16_t* free_tracks,const uint8_t* obs,
                    const uint8_t* cost,const uint8_t* tree,int start,
                    int left,int bottom,int right,int top,int via_cost,int *out,int limit) {
    const int n=nx*ny;
    if (start<0 || start>=n) return -1;
    auto h=[&](int u) {
        int x=u%nx,y=u%n/nx;
        return 10*(std::max({0,left-x,x-right})+std::max({0,bottom-y,y-top}));
    };
    std::vector<int> prev(n*4,-1), best(n*4,100000000);
    using Item=std::tuple<int,int,int>;
    std::priority_queue<Item,std::vector<Item>,std::greater<Item>> q;
    best[start]=0;
    q.emplace(h(start),0,start);
    while (!q.empty()) {
        auto [f,d,u]=q.top();q.pop();
        if (d!=best[u]) continue;
        if (tree[u]) {
            int k=0;
            for(int v=u;v!=-1;v=prev[v]){
                if(k>=limit) return -2;
                out[k++]=v;
            }
            return k;
        }
        int l=u/n, x=u%nx, y=u%n/nx;
        auto visit=[&](int v,int distance) {
            if (v<n && obs[v] && !tree[v]) return;
            int next=d+distance+cost[v];
            if(next>=best[v])return;
            prev[v]=u;best[v]=next;
            q.emplace(next+h(v),next,v);
        };
        if(l>0)visit(u-n,via_cost);
        if(l<3)visit(u+n,via_cost);
        if(l==0 && obs[u])continue;
        auto move=[&](int v){
            if(l==0 && obs[v])return;
            int avail=free_tracks[std::min(u,v)];
            if(avail>0)visit(v,10+(l==0?4:l==1?2:0)+(avail==1?3:avail==2?1:0));
        };
        bool hor=l%2==0;
        int step=hor?1:nx;
        if(hor?x>0:y>0) move(u-step);
        if(hor?x<nx-1:y<ny-1) move(u+step);
    }
    return 0;
}

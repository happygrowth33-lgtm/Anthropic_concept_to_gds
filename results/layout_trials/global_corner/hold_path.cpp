// Least-cost path on a preferred-direction, multilayer GCell graph.
// Even layers run horizontally. Odd layers run vertically. Zero remaining tracks block
// movement. Supply and via-access details still require detailed routing.
#include <algorithm>
#include <cstdint>
#include <queue>
#include <tuple>
#include <vector>
#include <cstdlib>

extern "C" int grid_path(int nx, int ny, const int16_t *room, int start, int dest,
                         const uint8_t *no_up, int *path, int limit) {
    const int n=nx*ny;
    const int count=(ALL_LAYERS?6:3), base=(ALL_LAYERS?2:5);
    if (start<0 || dest<0 || start>=count*n || dest>=count*n) return -1;
    const int dx=dest%nx, dy=(dest%n)/nx;
    auto h=[&](int u) {return 10*(std::abs(u%nx-dx)+std::abs(u%n/nx-dy));};
    std::vector<int> prev(count*n,-1), best(count*n,100000000);
    using Item=std::tuple<int,int,int>;
    std::priority_queue<Item,std::vector<Item>,std::greater<Item>> q;
    best[start]=0;
    q.emplace(h(start),0,start);
    while(!q.empty()) {
        auto [f,d,u]=q.top(); q.pop();
        if(best[u]!=d) continue;
        if(u==dest) {
            int k=0;
            for(int v=u;v!=-1;v=prev[v]) {
                if(k>=limit) return -2;
                path[k++]=v;
            }
            std::reverse(path,path+k);
            return k;
        }
        int layer=u/n, x=u%nx, y=u%n/nx;
        auto visit=[&](int v,int cost) {
            if(d+cost>=best[v]) return;
            best[v]=d+cost; prev[v]=u;
            q.emplace(best[v]+h(v),best[v],v);
        };
        if(layer>0) visit(u-n,44);
        if(layer<count-1) visit(u+n,44);
        bool horizontal=((layer+base)%2==0);
        int step=horizontal?1:nx;
        auto move=[&](int v) {
            int spare=room[std::min(u,v)];
            if(spare>0) visit(v,10+(layer+base==5?2:0)+(spare==1?2:0));
        };
        if(horizontal ? x>0 : y>0) move(u-step);
        if(horizontal ? x<nx-1 : y<ny-1) move(u+step);
    }
    return 0;
}

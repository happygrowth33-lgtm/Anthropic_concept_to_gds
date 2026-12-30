// Bounded, preferred-direction A* from M2 to M2. Reuse storage across bus bits.
#include <algorithm>
#include <climits>
#include <cstdint>
#include <cstdlib>
#include <queue>
#include <tuple>
#include <vector>
extern "C" int shorten(int nx,int ny,const int16_t* free_tracks,int a,int b,
                       int max_cost,int max_steps,int* result,int limit) {
    const int n=nx*ny;
    if (a<0 || a>=n || b<0 || b>=n || a==b) return 0;
    // The caller runs all searches on a single thread.
    static std::vector<int> prev,cost,touched;
    if (int(prev.size())!=6*n) {
        prev.resize(6*n);
        cost.assign(6*n,INT_MAX);
    } else for (int k:touched) cost[k]=INT_MAX;
    touched.clear();
    const int x=b%nx,y=b/nx;
    auto heuristic=[=](int u) {
        const int dx=std::abs(u%nx-x),dy=std::abs(u%n/nx-y);
        const int via=(u/n==0 && dy>0)?2:u/n;
        return (dx+dy)*10+via*44;
    };
    using Item=std::tuple<int,int,int>;
    std::priority_queue<Item,std::vector<Item>,std::greater<Item>> queue;
    prev[a]=-1;cost[a]=0;touched.push_back(a);
    queue.emplace(heuristic(a),0,a);
    int steps=0;
    while(!queue.empty()){
        auto [f,g,u]=queue.top();
        queue.pop();
        if (g!=cost[u]) continue;
        if (f>=max_cost) return 0;
        if (++steps>max_steps) return -1;
        if (u==b) {
            int k=0;
            for (int m=u;m>=0;m=prev[m]) {
                if(k==limit) return -2;
                result[k++]=m;
            }
            std::reverse(result,result+k);
            return k;
        }
        auto visit=[&](int v,int w) {
            const int h=heuristic(v);
            if (g+w>=cost[v] || g+w+h>=max_cost) return;
            if (cost[v]==INT_MAX) touched.push_back(v);
            cost[v]=g+w;prev[v]=u;
            queue.emplace(g+w+h,g+w,v);
        };
        const int l=u/n;
        if(l>0) visit(u-n,44);
        if(l<5) visit(u+n,44);
        const bool horizontal=l%2==0;
        const int stride=horizontal?1:nx;
        auto go=[&](int v) {
            int room=free_tracks[std::min(u,v)];
            if (room>0) visit(v,10+(room==1?1:0)+(l==3?1:0));
        };
        if(horizontal?u%nx>0:u%n/nx>0)go(u-stride);
        if(horizontal?u%nx<nx-1:u%n/nx<ny-1)go(u+stride);
    }
    return 0;
}

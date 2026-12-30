// Large persistent GDS arrays can live in a private disk-backed mapping.
// Ownership follows std::vector. Allocation failure stops the run.
#include <sys/mman.h>
#include <unistd.h>
#include <fcntl.h>
#include <cerrno>
#include <cstdlib>
#include <limits>
#include <new>
#include <type_traits>

template<class T> struct LayoutAllocator {
    using value_type = T;
    using is_always_equal = std::true_type;
    LayoutAllocator() noexcept = default;
    template<class Q> LayoutAllocator(const LayoutAllocator<Q>&) noexcept {}
    static constexpr size_t limit = 512u*1024u;
    T *allocate(size_t count) {
        if (count > std::numeric_limits<size_t>::max()/sizeof(T)) throw std::bad_alloc();
        size_t bytes = count*sizeof(T);
        if (bytes < limit) return std::allocator<T>{}.allocate(count);
        const char *dir = std::getenv("MDRC_SPILL_DIR");
        if (!dir || !*dir) throw std::bad_alloc();
        auto file = std::string(dir) + "/geometry-XXXXXX";
        int fd = mkstemp(&file[0]);
        if (fd<0) throw std::bad_alloc();
        if (unlink(file.c_str())!=0 || posix_fallocate(fd,0,bytes)!=0) {
            close(fd);
            throw std::bad_alloc();
        }
        void *addr = mmap(nullptr, bytes, PROT_READ|PROT_WRITE, MAP_SHARED, fd, 0);
        close(fd);
        if (addr==MAP_FAILED) throw std::bad_alloc();
        return static_cast<T*>(addr);
    }
    void deallocate(T *ptr, size_t count) noexcept {
        const auto bytes=count*sizeof(T);
        if (bytes < limit) std::allocator<T>{}.deallocate(ptr,count);
        else if (munmap(ptr,bytes)!=0) std::abort();
    }
};
template<class T, class U> bool operator==(const LayoutAllocator<T>&,const LayoutAllocator<U>&) noexcept {return true;}
template<class T, class U> bool operator!=(const LayoutAllocator<T>&,const LayoutAllocator<U>&) noexcept {return false;}
template<class T> using Stored = std::vector<T,LayoutAllocator<T>>;

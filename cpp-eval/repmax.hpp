// Native ports of the Go implementations in this repository (Apache-2.0).
// Serial boundary selection only; synchronization/parallel partitioning is not ported.
#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <vector>
#include "work.hpp"

namespace evaluation {
using Index = std::ptrdiff_t; // Reverse loops and offset - n must remain signed.
using Gear = std::array<std::uint64_t, 256>;

struct RepMaxParameters {
    Index n, h, peek;
    RepMaxParameters(Index minimum, Index horizon) : n(minimum), h(horizon), peek(0) {
        if (n < 64 || h < 0 || n > (std::numeric_limits<Index>::max() - h) / 2)
            throw std::invalid_argument("Require n >= 64, h >= 0 and representable 2*n+h");
        peek = 2*n + h;
    }
};

// Literal repeated-search reference. No candidate cache is shared with Optimized.
class Reference {
    RepMaxParameters p;
    const Gear& gear;
public:
    Reference(RepMaxParameters parameters, const Gear& table) : p(parameters), gear(table) {}
    void reset() {}
    Index next(const std::uint8_t* d, Index available, bool eof) {
        if (available < p.peek && !eof) throw std::invalid_argument("Incomplete lookahead");
        Index end = std::min(available, p.peek);
        if (end < 2*p.n) return end;
        end -= p.n; // Reserve a full minimum-sized tail, including at EOF.
        std::uint64_t initial = 0;
        for (Index i = p.n-64; i < p.n; ++i) { CDC_HASH_INPUT(d+i); initial = (initial << 1) + gear[d[i]]; }
        for (;;) {
            auto hash = initial, best = initial;
            Index cut = 0;
            for (Index i = 0; i < end-p.n && i < cut+p.n; ++i) {
                CDC_HASH_INPUT(d+p.n+i);
                hash = (hash << 1) + gear[d[p.n+i]];
                if (best < hash) { best = hash; cut = i+1; }
            }
            if (cut < p.n) return p.n+cut;
            end = cut;
        }
    }
};

struct Paths { std::uint64_t queued=0, completed=0, forced=0, recomputed=0; };

// Stateful port of rep_max_content_defined_chunker.go. Offsets survive buffer
// movement; the caller consumes exactly the returned length, once.
class Optimized {
    RepMaxParameters p;
    const Gear& gear;
    std::vector<Index> complete, incomplete;
    std::uint64_t current_hash=0, best_hash=0;
    void scan(const std::uint8_t* d, Index length, Index current,
              std::uint64_t& hash, std::uint64_t& best) {
        Index i = 0;
        // Preserve Go's eight-byte unroll to avoid presenting a scalar port as
        // equivalent optimization effort. All arithmetic wraps at 64 bits.
        for (; i+8 <= length; i += 8) {
            CDC_HASH_INPUT(d+i);
            const auto base = hash;
            auto s = gear[d[i]];
            auto h = (base << 1) + s;
            if (best < h) { best=h; incomplete.push_back(current+i+1); }
#define REP_STEP(K) CDC_HASH_INPUT(d+i+K-1); s=(s<<1)+gear[d[i+K-1]]; h=(base<<K)+s; \
            if (best<h) { best=h; incomplete.push_back(current+i+K); }
            REP_STEP(2) REP_STEP(3) REP_STEP(4) REP_STEP(5)
            REP_STEP(6) REP_STEP(7) REP_STEP(8)
#undef REP_STEP
            hash=h;
        }
        for (; i<length; ++i) {
            CDC_HASH_INPUT(d+i);
            hash=(hash<<1)+gear[d[i]];
            if (best<hash) { best=hash; incomplete.push_back(current+i+1); }
        }
    }
public:
    Paths paths; // Optional instrumentation lives outside the hashing loop.
    Optimized(RepMaxParameters parameters, const Gear& table) : p(parameters), gear(table) {
        complete.reserve(static_cast<std::size_t>(p.peek/p.n));
        incomplete.reserve(32);
    }
    void reset() { complete.clear(); incomplete.clear(); current_hash=best_hash=0; paths={}; }
    Index next(const std::uint8_t* d, Index available, bool eof) {
        if (!complete.empty()) {
            const auto first=complete.back();
            if (available<first) throw std::invalid_argument("Missing queued chunk bytes");
            complete.pop_back(); ++paths.queued; return first;
        }
        if (available<p.peek && !eof) throw std::invalid_argument("Incomplete lookahead");
        const Index end=std::min(available,p.peek);
        if (end<2*p.n) return end;
        const Index limit=end-p.n;
        Index current=0;
        std::uint64_t hash=0, best=0;
        if (incomplete.size()>=2) {
            current=incomplete.back(); incomplete.pop_back();
            hash=current_hash; best=best_hash;
        } else {
            incomplete.assign(1,0);
            for (Index i=p.n-64;i<p.n;++i) { CDC_HASH_INPUT(d+i); hash=(hash<<1)+gear[d[i]]; }
            best=hash;
        }
        Index pos=p.n+current;
        for (;;) {
            Index length=limit-pos;
            Index original=-1;
            const Index before=incomplete.back()+p.n-1-current;
            if (length>before) { length=before; original=static_cast<Index>(incomplete.size()); }
            else if (!length) break;
            if (length<0) throw std::logic_error("Negative hash region");
            scan(d+pos,length,current,hash,best);
            if (static_cast<Index>(incomplete.size())==original) {
                ++paths.completed;
                const auto previous=complete.size();
                Index next=incomplete.back();
                for (Index i=static_cast<Index>(incomplete.size())-3;next>=p.n;--i) {
                    const Index chunk=incomplete.at(static_cast<std::size_t>(i));
                    if (next-chunk>=p.n) { complete.push_back(next-chunk); next=chunk; --i; }
                }
                complete.push_back(p.n+next);
                std::reverse(complete.begin()+previous,complete.end());
                incomplete.resize(1); current=0;
                CDC_HASH_INPUT(d+pos+length); hash=(hash<<1)+gear[d[pos+length]]; best=hash;
                pos+=length+1;
            } else { current+=length; pos+=length; }
        }
        incomplete.push_back(current);
        Index first;
        if (!complete.empty()) {
            std::reverse(complete.begin(),complete.end());
            first=complete.back(); complete.pop_back();
        } else {
            ++paths.forced;
            Index first_index=static_cast<Index>(incomplete.size())-2;
            for (Index max_chunk=incomplete[first_index]-p.n,i=first_index-2;max_chunk>=0;--i) {
                const Index chunk=incomplete.at(static_cast<std::size_t>(i));
                if (chunk<=max_chunk) { first_index=i; max_chunk=chunk-p.n; --i; }
            }
            first=p.n+incomplete[first_index];
            Index reusable=first_index+1;
            for (;;) {
                const Index offset=incomplete[reusable]-first;
                if (offset>=0) {
                    for (Index i=reusable;i<static_cast<Index>(incomplete.size());++i) incomplete[i]-=first;
                    if (!offset) incomplete.erase(incomplete.begin(),incomplete.begin()+reusable);
                    else {
                        ++paths.recomputed;
                        // Rebuild the missing prefix, then retain the saved suffix.
                        // This is equivalent to Go's in-place splice/rotate. Reuse
                        // a scratch vector only on this uncommon path.
                        std::vector<Index> rebuilt{0};
                        std::uint64_t rh=0;
                        for (Index i=p.n-64;i<p.n;++i) { CDC_HASH_INPUT(d+first+i); rh=(rh<<1)+gear[d[first+i]]; }
                        auto rb=rh;
                        for (Index i=0;i<offset-1;++i) {
                            CDC_HASH_INPUT(d+first+p.n+i);
                            rh=(rh<<1)+gear[d[first+p.n+i]];
                            if (rb<rh) { rb=rh; rebuilt.push_back(i+1); }
                        }
                        rebuilt.insert(rebuilt.end(),incomplete.begin()+reusable,incomplete.end());
                        incomplete.swap(rebuilt);
                    }
                    break;
                }
                if (++reusable==static_cast<Index>(incomplete.size())) { incomplete.resize(1); break; }
            }
        }
        current_hash=hash; best_hash=best;
        return first;
    }
};
} // namespace evaluation

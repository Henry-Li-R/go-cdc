// Scalar MaxCDC reference, matching simple_max_content_defined_chunker.go.
#pragma once
#include "repmax.hpp"

namespace evaluation {
class MaxReference {
    Index n, maximum, peek;
    const Gear& gear;
public:
    MaxReference(Index minimum, Index max_size, const Gear& table)
        : n(minimum), maximum(max_size), peek(0), gear(table) {
        if (n<64 || maximum<n || maximum>std::numeric_limits<Index>::max()-n)
            throw std::invalid_argument("Invalid MaxCDC minimum/maximum");
        peek=n+maximum;
    }
    void reset() {}
    Index next(const std::uint8_t* data, Index available, bool eof) {
        if (available<peek && !eof) throw std::invalid_argument("Incomplete MaxCDC lookahead");
        Index end=std::min(available,peek);
        if (end<2*n) return end;
        end-=n; // Reserve the minimum-sized EOF tail, as in the Go oracle.
        std::uint64_t hash=0;
        for (Index i=n-64;i<n;++i) { CDC_HASH_INPUT(data+i); hash=(hash<<1)+gear[data[i]]; }
        auto best=hash;
        Index cut=n;
        for (Index i=n;i<end;++i) {
            CDC_HASH_INPUT(data+i);
            hash=(hash<<1)+gear[data[i]];
            if (best<hash) { best=hash; cut=i+1; }
        }
        return cut;
    }
};
} // namespace evaluation

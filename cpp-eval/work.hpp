// Untimed rolling-hash input instrumentation. Regular builds compile to no-op.
#pragma once
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace evaluation::work {
#ifdef CDC_COUNT_WORK
inline std::uintptr_t start=0;
inline std::uint64_t length=0, updates=0, covered=0;
inline bool active=false;
inline std::vector<std::uint8_t> seen;
inline void begin(const std::uint8_t* data, std::uint64_t bytes) {
    start=reinterpret_cast<std::uintptr_t>(data); length=bytes;
    updates=covered=0; seen.assign(static_cast<std::size_t>((bytes+7)/8),0); active=true;
}
inline void hash_input(const void* pointer) {
    if (!active) return;
    const auto address=reinterpret_cast<std::uintptr_t>(pointer);
    if (address<start || address-start>=length) throw std::logic_error("Hash instrumentation outside input");
    const auto offset=address-start;
    const auto mask=static_cast<std::uint8_t>(1U<<(offset%8));
    ++updates;
    if (!(seen[offset/8]&mask)) { seen[offset/8]|=mask; ++covered; }
}
#endif
} // namespace evaluation::work

#ifdef CDC_COUNT_WORK
#define CDC_HASH_INPUT(P) ::evaluation::work::hash_input(P)
#else
#define CDC_HASH_INPUT(P) ((void)0)
#endif

#include "repmax.hpp"
#include "maxcdc.hpp"
#include <chrono>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <string>

#ifdef WITH_DEDUPBENCH
#include "ae_chunking.hpp"
#include "fastcdc.hpp"
#include "rabins_chunking.hpp"
#include "ram_chunking.hpp"
#include "sha256_hashing.hpp"
#ifdef SHARED_MAXCDC_PORTS
#include "maxcdc_chunking.hpp"
#include "repmaxcdc_chunking.hpp"
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <unistd.h>
#endif
bool disable_hashing=false; // Required by the linked common implementation.
#endif

using namespace evaluation;
namespace {
std::uint64_t read64(std::istream& in) {
    std::uint8_t b[8];
    if (!in.read(reinterpret_cast<char*>(b),8)) throw std::runtime_error("Truncated uint64");
    std::uint64_t v=0;
    for (int i=7;i>=0;--i) v=(v<<8)|b[i];
    return v;
}
void write64(std::ostream& out,std::uint64_t v) {
    for (int i=0;i<8;++i) { out.put(static_cast<char>(v&255)); v>>=8; }
}
Gear read_gear(std::istream& in) { Gear g; for (auto& v:g) v=read64(in); return g; }
std::vector<std::uint8_t> read_file(const std::string& path) {
    std::ifstream in(path,std::ios::binary|std::ios::ate);
    if (!in) throw std::runtime_error("Cannot open input: "+path);
    const auto size=in.tellg();
    if (size<0 || static_cast<std::uintmax_t>(size)>static_cast<std::uintmax_t>(std::numeric_limits<Index>::max()))
        throw std::runtime_error("Input size is not representable");
    std::vector<std::uint8_t> data(static_cast<std::size_t>(size));
    in.seekg(0);
    if (!data.empty() && !in.read(reinterpret_cast<char*>(data.data()),size)) throw std::runtime_error("Input read failed");
    return data;
}
struct Method {
    virtual ~Method()=default;
    virtual void reset()=0;
    virtual Index next(const std::uint8_t*,Index,bool)=0;
#ifdef WITH_DEDUPBENCH
    virtual Chunking_Technique* technique() { return nullptr; }
#endif
};
template<class T> struct Port final:Method {
    T implementation;
    Port(RepMaxParameters p,const Gear& g):implementation(p,g) {}
    void reset() override { implementation.reset(); }
    Index next(const std::uint8_t* d,Index s,bool eof) override { return implementation.next(d,s,eof); }
};
struct Fixed final:Method {
    Index size;
    explicit Fixed(Index n):size(n) { if (n<=0) throw std::invalid_argument("Invalid fixed size"); }
    void reset() override {}
    Index next(const std::uint8_t*,Index s,bool) override { return std::min(size,s); }
};
struct MaxPort final:Method {
    MaxReference implementation;
    MaxPort(Index n,Index maximum,const Gear& gear):implementation(n,maximum,gear) {}
    void reset() override { implementation.reset(); }
    Index next(const std::uint8_t* d,Index s,bool eof) override { return implementation.next(d,s,eof); }
};
#ifdef WITH_DEDUPBENCH
struct Native final:Method {
    std::string algorithm,config_path;
    std::unique_ptr<Chunking_Technique> implementation;
    Native(std::string a,std::string c):algorithm(std::move(a)),config_path(std::move(c)) { reset(); }
    void reset() override {
        Config c(config_path);
        if (c.get_simd_mode()!=SIMD_Mode::NONE) throw std::invalid_argument("Require simd_mode=none");
        if (algorithm=="native-fastcdc") implementation=std::make_unique<FastCDC>(c);
        else if (algorithm=="native-ae") implementation=std::make_unique<AE_Chunking>(c);
        else if (algorithm=="native-ram") implementation=std::make_unique<RAM_Chunking>(c);
        else if (algorithm=="native-rabin") implementation=std::make_unique<Rabins_Chunking>(c);
        else throw std::invalid_argument("Unknown native method");
    }
    Chunking_Technique* technique() override { return implementation.get(); }
    Index next(const std::uint8_t* d,Index s,bool) override {
        if (!s) return 0; // The original stream driver never calls cutpoint on empty input.
        // The native interface is mutable, but these scalar implementations only read input.
        return static_cast<Index>(implementation->find_cutpoint(reinterpret_cast<char*>(const_cast<std::uint8_t*>(d)),s));
    }
};
#ifdef SHARED_MAXCDC_PORTS
// Ryan's shared DedupBench MaxCDC/RepMaxCDC classes, constructed from an
// ordinary DedupBench config (written to a private temporary file, outside any
// timer). They embed the Go Gear table, so the supplied table must match it.
struct Shared final:Method {
    std::unique_ptr<Chunking_Technique> implementation;
    Shared(bool rep,Index n,Index h,const Gear& gear) {
        for (std::size_t i=0;i<gear.size();++i)
            if (gear[i]!=MaxCDC_Chunking::GEAR_TABLE[i]) throw std::invalid_argument("Shared ports require the Go default Gear table");
        const auto peek=rep?2*n+h:n+h;
        std::string text="simd_mode=none\nbuffer_size="+std::to_string(peek)+"\n";
        text+=rep?"chunking_algo=repmaxcdc\nrepmaxcdc_min_block_size="+std::to_string(n)+"\nrepmaxcdc_horizon_size="+std::to_string(h)+"\n"
                 :"chunking_algo=maxcdc\nmaxcdc_min_block_size="+std::to_string(n)+"\nmaxcdc_max_block_size="+std::to_string(h)+"\n";
        auto path=(std::filesystem::temp_directory_path()/"cdc-shared-XXXXXX").string();
        const int fd=mkstemp(path.data());
        if (fd<0) throw std::runtime_error("Cannot create temporary config");
        const bool wrote=write(fd,text.data(),text.size())==static_cast<ssize_t>(text.size());
        close(fd);
        try {
            if (!wrote) throw std::runtime_error("Cannot write temporary config");
            Config c(path);
            if (rep) implementation=std::make_unique<RepMaxCDC_Chunking>(c);
            else implementation=std::make_unique<MaxCDC_Chunking>(c);
        } catch (...) { std::remove(path.c_str()); throw; }
        std::remove(path.c_str());
    }
    void reset() override {} // Stateless: every cut depends only on its lookahead.
    Chunking_Technique* technique() override { return implementation.get(); }
    Index next(const std::uint8_t* d,Index s,bool) override {
        if (!s) return 0;
        return static_cast<Index>(implementation->find_cutpoint(reinterpret_cast<char*>(const_cast<std::uint8_t*>(d)),s));
    }
};
#endif
#endif
std::unique_ptr<Method> make_method(const std::string& algorithm,Index n,Index h,const Gear& gear,const std::string& config) {
#ifdef SHARED_MAXCDC_PORTS
    // Shared-source build: the "reference" names denote Ryan's classes. Our
    // independent ports remain in ordinary builds as the cross-check.
    if (algorithm=="repmax-reference") return std::make_unique<Shared>(true,n,h,gear);
    if (algorithm=="maxcdc-reference") return std::make_unique<Shared>(false,n,h,gear);
#endif
    if (algorithm=="repmax-reference") return std::make_unique<Port<Reference>>(RepMaxParameters(n,h),gear);
    if (algorithm=="repmax-optimized") return std::make_unique<Port<Optimized>>(RepMaxParameters(n,h),gear);
    if (algorithm=="maxcdc-reference") return std::make_unique<MaxPort>(n,h,gear);
    if (algorithm=="fixed") return std::make_unique<Fixed>(n);
#ifdef WITH_DEDUPBENCH
    if (algorithm.rfind("native-",0)==0) return std::make_unique<Native>(algorithm,config);
#else
    (void)config;
#endif
    throw std::invalid_argument("Unknown or unbuilt algorithm: "+algorithm);
}

// Simulates refills with arbitrary positive short reads. No partial view is
// passed as EOF: fill the lookahead before asking the algorithm for a cut.
template<class M> std::vector<Index> buffered(M& method,const std::vector<std::uint8_t>& data,Index peek,Index capacity,Index block) {
    if (capacity<peek || block<=0) throw std::invalid_argument("Invalid buffer or read block");
    std::vector<std::uint8_t> buffer(static_cast<std::size_t>(capacity));
    Index loaded=0,available=0,consumed=0;
    std::vector<Index> cuts;
    for (;;) {
        while (available<capacity && loaded<static_cast<Index>(data.size())) {
            const Index count=std::min({capacity-available,block,static_cast<Index>(data.size())-loaded});
            std::memcpy(buffer.data()+available,data.data()+loaded,static_cast<std::size_t>(count));
            loaded+=count; available+=count;
        }
        // Physical capacity/short reads must not change the algorithm's logical
        // search interval or masquerade as EOF before that interval is full.
        const Index view=std::min(available,peek);
        const Index length=method.next(buffer.data(),view,loaded==static_cast<Index>(data.size()) && available<=peek);
        if (!available) { if (length) throw std::logic_error("Nonempty cut at EOF"); break; }
        if (length<=0 || length>available || length>peek) throw std::logic_error("Invalid emitted length");
        if (std::memcmp(buffer.data(),data.data()+consumed,static_cast<std::size_t>(length))) throw std::logic_error("Reconstruction failed");
        cuts.push_back(length); consumed+=length; available-=length;
        std::memmove(buffer.data(),buffer.data()+length,static_cast<std::size_t>(available));
    }
    if (consumed!=static_cast<Index>(data.size())) throw std::logic_error("Incomplete coverage");
    return cuts;
}
void verify(const std::string& path) {
    std::ifstream in(path,std::ios::binary);
    char magic[4];
    if (!in.read(magic,4) || std::memcmp(magic,"CDC1",4)) throw std::runtime_error("Invalid fixtures");
    std::uint64_t cases=0;
    Paths total;
    while (in.peek()!=std::char_traits<char>::eof()) {
        const auto n=static_cast<Index>(read64(in)),h=static_cast<Index>(read64(in));
        const auto size=read64(in),count=read64(in);
        const auto gear=read_gear(in);
        std::vector<Index> expected;
        for (std::uint64_t i=0;i<count;++i) expected.push_back(static_cast<Index>(read64(in)));
        std::vector<std::uint8_t> data(static_cast<std::size_t>(size));
        if (size && !in.read(reinterpret_cast<char*>(data.data()),static_cast<std::streamsize>(size))) throw std::runtime_error("Truncated fixture data");
        const RepMaxParameters p(n,h);
        Reference reference(p,gear); Optimized optimized(p,gear);
        for (int layout=0;layout<3;++layout) {
            const Index capacity=p.peek+(layout==1?1:layout==2?p.peek+17:0);
            const Index block=layout==0?1:layout==1?7:capacity;
            reference.reset(); optimized.reset();
            const auto a=buffered(reference,data,p.peek,capacity,block);
            const auto b=buffered(optimized,data,p.peek,capacity,block);
            if (a!=expected || b!=expected) throw std::runtime_error("Boundary mismatch in fixture "+std::to_string(cases)+", layout "+std::to_string(layout));
            for (auto length:b) if (length<=0 || length>=2*n || (size>=static_cast<std::uint64_t>(n) && length<n)) throw std::logic_error("Independent size bound failed");
            total.queued+=optimized.paths.queued; total.completed+=optimized.paths.completed;
            total.forced+=optimized.paths.forced; total.recomputed+=optimized.paths.recomputed;
            // Reuse after both nonempty and empty files, preserving parameters.
            optimized.reset();
            if (!buffered(optimized,{},p.peek,capacity,block).empty()) throw std::logic_error("Empty reset failed");
            optimized.reset();
            if (buffered(optimized,data,p.peek,capacity,block)!=expected) throw std::logic_error("File reuse failed");
        }
        ++cases;
    }
    // API preconditions must fail explicitly, including arithmetic overflow.
    for (auto pair: {std::pair<Index,Index>{63,0},{64,-1},{std::numeric_limits<Index>::max(),0},{64,std::numeric_limits<Index>::max()}}) {
        bool rejected=false;
        try { RepMaxParameters bad(pair.first,pair.second); } catch (const std::invalid_argument&) { rejected=true; }
        if (!rejected) throw std::logic_error("Accepted invalid parameters");
    }
    const Gear zero{};
    Reference r(RepMaxParameters(64,64),zero); Optimized o(RepMaxParameters(64,64),zero);
    std::vector<std::uint8_t> small(100);
    for (int kind=0;kind<2;++kind) {
        bool rejected=false;
        try { if (kind) o.next(small.data(),100,false); else r.next(small.data(),100,false); }
        catch (const std::invalid_argument&) { rejected=true; }
        if (!rejected) throw std::logic_error("Accepted incomplete lookahead");
    }
    if (!cases || !total.queued || !total.completed || !total.forced || !total.recomputed) throw std::logic_error("Missing control path coverage");
    std::cout<<"{\"cases\":"<<cases<<",\"layouts\":3,\"queued\":"<<total.queued<<",\"completed\":"<<total.completed<<",\"forced\":"<<total.forced<<",\"recomputed\":"<<total.recomputed<<"}\n";
}
Index number(const char* text) {
    std::string value(text); std::size_t end=0;
    const auto result=std::stoll(value,&end);
    if (end!=value.size() || result<0 || static_cast<std::uintmax_t>(result)>static_cast<std::uintmax_t>(std::numeric_limits<Index>::max())) throw std::invalid_argument("Invalid integer");
    return static_cast<Index>(result);
}
} // namespace

int main(int argc,char** argv) {
    try {
        if (argc==3 && std::string(argv[1])=="verify") { verify(argv[2]); return 0; }
        if (argc!=11) throw std::invalid_argument("Usage: runner (cuts|bench|native-stream) ALGORITHM N H TABLE_OR_CONFIG INPUT PEEK CAPACITY BLOCK REPEATS; or runner verify FIXTURES");
        const std::string mode=argv[1],algorithm=argv[2];
        const auto n=number(argv[3]),h=number(argv[4]),peek=number(argv[7]),capacity=number(argv[8]),block=number(argv[9]),repeats=number(argv[10]);
        if (peek<=0 || capacity<peek || block<=0 || repeats<=0) throw std::invalid_argument("Invalid runner parameters");
        const bool rep=algorithm.rfind("repmax-",0)==0;
        Gear gear{};
        if (rep || algorithm=="maxcdc-reference") {
            if (rep && peek!=RepMaxParameters(n,h).peek) throw std::invalid_argument("RepMax peek must equal 2*n+h");
            if (!rep && (h<n || h>std::numeric_limits<Index>::max()-n || peek!=n+h))
                throw std::invalid_argument("MaxCDC peek must equal minimum+maximum");
            std::ifstream table(argv[5],std::ios::binary); gear=read_gear(table);
            if (table.peek()!=std::char_traits<char>::eof()) throw std::invalid_argument("Oversized Gear table");
        }
        const auto data=read_file(argv[6]); // All I/O is outside the resident timer.
        auto method=make_method(algorithm,n,h,gear,argv[5]);
        if (mode=="cuts") {
            const auto cuts=buffered(*method,data,peek,capacity,block);
            for (auto size:cuts) write64(std::cout,static_cast<std::uint64_t>(size));
            if (!std::cout) throw std::runtime_error("Output failed");
        }
        else if (mode=="count" || mode=="work") {
#ifdef CDC_COUNT_WORK
            if (mode=="work") work::begin(data.data(),data.size());
#else
            if (mode=="work") throw std::invalid_argument("Work mode requires an instrumented build");
#endif
            // Calibration needs counts, not millions of serialized lengths.
            // Use the resident view also exercised by the timed digest checks.
            Index offset=0;
            std::uint64_t count=0,digest=0;
            method->reset();
            while (offset<static_cast<Index>(data.size())) {
                const auto available=std::min(peek,static_cast<Index>(data.size())-offset);
                const auto size=method->next(data.data()+offset,available,static_cast<Index>(data.size())-offset<=peek);
                if (size<=0 || size>available || (rep && (size>=2*n || (data.size()>=static_cast<std::size_t>(n) && size<n))))
                    throw std::logic_error("Invalid calibration cut");
                offset+=size; ++count;
                digest=digest*0x100000001b3ULL+static_cast<std::uint64_t>(offset);
            }
            std::cout<<"{\"bytes\":"<<data.size()<<",\"chunks\":"<<count<<",\"boundary_digest\":"<<digest;
#ifdef CDC_COUNT_WORK
            if (mode=="work") {
                std::cout<<",\"hash_input_updates\":"<<work::updates<<",\"hash_covered_bytes\":"<<work::covered;
                work::active=false;
            }
#endif
            std::cout<<"}\n";
        }
#ifdef WITH_DEDUPBENCH
        else if (mode=="native-stream") {
            auto* technique=method->technique();
            if (!technique) throw std::invalid_argument("native-stream requires a DedupBench implementation");
            technique->stream_buffer_size=peek;
            technique->hash_method=std::make_unique<SHA256_Hashing>();
            std::string bytes(data.begin(),data.end());
            std::istringstream input(bytes);
            std::vector<std::string> hashes;
            technique->chunk_stream(hashes,input);
            for (const auto& record:hashes) {
                const auto comma=record.find(',');
                if (comma!=64) throw std::logic_error("Invalid native hash record");
                write64(std::cout,std::stoull(record.substr(comma+1)));
            }
        }
#endif
        else if (mode=="bench") {
#ifdef CDC_COUNT_WORK
            throw std::invalid_argument("Never time an instrumented build");
#endif
            std::uint64_t expected_digest=0,expected_count=0;
            for (Index repeat=-1;repeat<repeats;++repeat) { // One untimed warmup.
                double accumulated=0;
                std::uint64_t iterations=0, count=0, digest=0;
                do {
                    method->reset(); // Construction, parsing, and table setup excluded.
                    Index offset=0; count=0; digest=0;
                    const auto begin=std::chrono::steady_clock::now();
                    while (offset<static_cast<Index>(data.size())) {
                        const auto available=std::min(peek,static_cast<Index>(data.size())-offset);
                        const auto size=method->next(data.data()+offset,available,static_cast<Index>(data.size())-offset<=peek);
                        if (size<=0 || size>available || (rep && (size>=2*n || (data.size()>=static_cast<std::size_t>(n) && size<n)))) throw std::logic_error("Invalid resident cut");
                        offset+=size; ++count;
                        digest=digest*0x100000001b3ULL+static_cast<std::uint64_t>(offset);
                    }
                    const auto seconds=std::chrono::duration<double>(std::chrono::steady_clock::now()-begin).count();
                    accumulated+=seconds; ++iterations;
                    if (repeat==-1) { expected_count=count; expected_digest=digest; }
                    else if (count!=expected_count || digest!=expected_digest) throw std::logic_error("Nondeterministic resident output");
                } while (repeat>=0 && !data.empty() && accumulated<0.020);
                if (repeat>=0) {
                    std::cout<<std::setprecision(17)<<"{\"repeat\":"<<repeat<<",\"bytes\":"<<data.size()<<",\"chunks\":"<<count<<",\"boundary_digest\":"<<digest<<",\"iterations\":"<<iterations<<",\"cumulative_seconds\":"<<accumulated<<",\"seconds\":"<<(accumulated/static_cast<double>(iterations))<<"}\n";
                }
            }
        } else throw std::invalid_argument("Unknown mode");
        return 0;
    } catch (const std::exception& error) { std::cerr<<error.what()<<'\n'; return 1; }
}

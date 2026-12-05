// Cross-language fixture: use the production C++ encoder and socket decoder.
#include "prento/net.hpp"
#include <iostream>
#include <iterator>
#include <string>
#include <sys/socket.h>

namespace prento { std::atomic_bool stopping=false; }

int main(int argc, char** argv) {
    using namespace prento;
    if (argc < 2) return 2;
    if (std::string(argv[1]) == "checksum" && argc == 2) {
        std::string payload{std::istreambuf_iterator<char>(std::cin),std::istreambuf_iterator<char>()};
        std::cout << checksum(payload) << '\n';
        return std::cout ? 0 : 1;
    }
    if (argc != 3) return 2;
    const std::array<Header,4> cases{{
        {Announce,true,true,0x0123456789abcdefULL,0x12345678U,0x90abcdefU,0xfedcba9876543210ULL},
        {Grant,false,false,1,1,1,1},
        {Ack,true,false,UINT64_MAX,UINT32_MAX,UINT32_MAX,UINT64_MAX},
        {Reject,false,true,0x8000000000000000ULL,0x80000000U,0x80000000U,0x8000000000000000ULL},
    }};
    std::string index(argv[2]);
    if (index.size()!=1 || index[0]<'0' || index[0]>'3') return 2;
    auto expected=cases[index[0]-'0'];
    if (std::string(argv[1]) == "encode") {
        auto b=encode(expected);
        std::cout.write(reinterpret_cast<const char*>(b.data()),b.size());
        return std::cout ? 0 : 1;
    }
    if (std::string(argv[1]) == "decode") {
        std::array<char,32> b{};
        if (!std::cin.read(b.data(),b.size())) return 1;
        int fds[2];
        if (::socketpair(AF_UNIX,SOCK_STREAM,0,fds)) return 1;
        Socket writer(fds[0]), reader(fds[1]);
        try {
            io(writer.get(),b.data(),b.size(),true,1000);
            auto h=read_header(reader.get(),1000);
            return h.type==expected.type && h.critical==expected.critical && h.credit==expected.credit &&
                   h.id==expected.id && h.bytes==expected.bytes && h.hash==expected.hash &&
                   h.intended_ns==expected.intended_ns ? 0 : 1;
        } catch(const std::exception&) { return 1; }
    }
    return 2;
}

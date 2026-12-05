#include "prento/events.hpp"
#include <csignal>
#include <iostream>
#include <string>
#include <sys/resource.h>

int main(int argc,char** argv) {
    if(argc!=3)return 2;
    try {
        prento::Events events(argv[1],"producer",1);
        auto mode=std::string(argv[2]);
        if(mode=="scheduled") {
            timespec a{},b{};
            if(::clock_gettime(CLOCK_MONOTONIC,&a)!=0)return 2;
            auto intended=prento::now_ns()+1000000000ULL;
            events.scheduled(1,intended);
            if(::clock_gettime(CLOCK_MONOTONIC,&b)!=0)return 2;
            events.finish();
            std::cout << static_cast<std::uint64_t>(a.tv_sec)*1000000000ULL+static_cast<std::uint64_t>(a.tv_nsec)
                      << ' ' << static_cast<std::uint64_t>(b.tv_sec)*1000000000ULL+static_cast<std::uint64_t>(b.tv_nsec) << '\n';
            return 0;
        }
        events.mark(1,"created");
        if(mode=="overflow")events.mark(1,"enqueued");
        if(mode=="write-error") {
            std::signal(SIGXFSZ,SIG_IGN);
            rlimit limit{1,1};
            if(::setrlimit(RLIMIT_FSIZE,&limit)!=0)return 2;
        }
        events.finish();
        return 0;
    } catch(const std::exception&) {return 1;}
}

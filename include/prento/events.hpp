#pragma once

#include "app.hpp"
#include <fcntl.h>
#include <time.h>
#include <unistd.h>
#include <cstdio>
#include <cstdint>
#include <filesystem>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>

namespace prento {
// Optional diagnostic trace. Buffering is bounded and never changes protocol
// decisions; a clock, capacity or write failure makes the run fail at close.
class Events {
    struct Row { std::uint64_t id,ns,uncertainty; const char* stage; const char* outcome; };
    static constexpr std::size_t default_limit=1000000;
    std::mutex mutex_;
    std::vector<Row> rows_;
    std::string role_;
    std::size_t limit_;
    int pid_;
    std::FILE* file_;
    bool overflow_=false,clock_error_=false;
    static bool clock(std::uint64_t& ns) noexcept {
        timespec ts{};
        if (::clock_gettime(CLOCK_MONOTONIC,&ts)!=0 || ts.tv_sec<0 || ts.tv_nsec<0 || ts.tv_nsec>=1000000000) return false;
        auto seconds=static_cast<std::uint64_t>(ts.tv_sec), nanos=static_cast<std::uint64_t>(ts.tv_nsec);
        if (seconds>(std::numeric_limits<std::uint64_t>::max()-nanos)/1000000000ULL) return false;
        ns=seconds*1000000000ULL+nanos;return true;
    }
    void add(std::uint64_t id,const char* stage,const char* outcome,std::uint64_t ns,std::uint64_t uncertainty,bool valid) noexcept {
        std::lock_guard lock(mutex_);
        if (!valid) {clock_error_=true;return;}
        if(rows_.size()>=limit_) {overflow_=true;return;}
        try {rows_.push_back({id,ns,uncertainty,stage,outcome});} catch(...) {overflow_=true;}
    }
public:
    Events(const std::string& dir,const std::string& role,std::size_t limit=default_limit):role_(role),limit_(limit),pid_(static_cast<int>(::getpid())),file_(nullptr) {
        if(role!="producer" && role!="collector" && role!="sink") throw std::invalid_argument("invalid event role");
        if(!limit)throw std::invalid_argument("invalid event capacity");
        std::filesystem::create_directories(dir);
        auto path=dir+"/"+role+"-"+std::to_string(pid_)+"-events.jsonl";
        int fd=::open(path.c_str(),O_WRONLY|O_CREAT|O_EXCL,0644);
        if(fd<0) throw std::runtime_error("cannot create event output");
        file_=::fdopen(fd,"w");
        if(!file_){::close(fd);throw std::runtime_error("cannot open event stream");}
    }
    Events(const Events&)=delete;
    Events& operator=(const Events&)=delete;
    ~Events(){if(file_)std::fclose(file_);}
    void mark(std::uint64_t id,const char* stage,const char* outcome="") noexcept {
        std::uint64_t ns=0;auto ok=clock(ns);add(id,stage,outcome,ns,0,ok);
    }
    // Convert the C++ steady-clock intended timestamp to CLOCK_MONOTONIC;
    // its bracket width is included because the sample is not simultaneous.
    void scheduled(std::uint64_t id,std::uint64_t intended) noexcept {
        auto before=Clock::now();std::uint64_t ns=0;auto ok=clock(ns);auto after=Clock::now();
        auto midpoint=before+(after-before)/2;
        auto mid=std::chrono::duration_cast<std::chrono::nanoseconds>(midpoint.time_since_epoch()).count();
        auto width=std::chrono::duration_cast<std::chrono::nanoseconds>(after-before).count();
        if(mid<0 || width<0)ok=false;
        if(ok){
            auto origin=static_cast<std::uint64_t>(mid);
            if(intended>=origin){auto d=intended-origin;if(d>std::numeric_limits<std::uint64_t>::max()-ns)ok=false;else ns+=d;}
            else {auto d=origin-intended;if(d>ns)ok=false;else ns-=d;}
        }
        add(id,"intended","",ns,ok?static_cast<std::uint64_t>(width)+1:0,ok);
    }
    void finish() {
        std::lock_guard lock(mutex_);
        bool failed=false;
        for(const auto& row:rows_) {
            if(std::fprintf(file_,"{\"schema_version\":1,\"record_type\":\"event\",\"role\":\"%s\",\"pid\":%d,\"id\":%llu,\"stage\":\"%s\",\"monotonic_ns\":%llu,\"uncertainty_ns\":%llu,\"outcome\":\"%s\"}\n",role_.c_str(),pid_,static_cast<unsigned long long>(row.id),row.stage,static_cast<unsigned long long>(row.ns),static_cast<unsigned long long>(row.uncertainty),row.outcome)<0){failed=true;break;}
        }
        char ns[128]{};auto n=::readlink("/proc/self/ns/time",ns,sizeof(ns)-1);
        std::string time_ns=n>0?std::string(ns,static_cast<std::size_t>(n)):"unavailable";
        if(!failed && std::fprintf(file_,"{\"schema_version\":1,\"record_type\":\"trailer\",\"role\":\"%s\",\"pid\":%d,\"clock\":\"CLOCK_MONOTONIC\",\"time_namespace\":\"%s\",\"event_count\":%zu,\"overflow\":%s,\"clock_error\":%s,\"complete\":%s}\n",role_.c_str(),pid_,time_ns.c_str(),rows_.size(),overflow_?"true":"false",clock_error_?"true":"false",overflow_||clock_error_?"false":"true")<0)failed=true;
        if(std::fclose(file_)!=0)failed=true;
        file_=nullptr;
        if(failed || overflow_ || clock_error_)throw std::runtime_error("event recording failed or lost data");
    }
};
}

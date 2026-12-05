#include <cerrno>
#include <cstdint>
#include <iostream>
#include <time.h>

int main() {
    timespec value{};
    if (::clock_gettime(CLOCK_MONOTONIC, &value) != 0) return 1;
    std::cout << static_cast<std::uint64_t>(value.tv_sec)*1000000000ULL + static_cast<std::uint64_t>(value.tv_nsec) << '\n';
    return std::cout ? 0 : 1;
}

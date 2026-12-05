// Emit reference values from the standard C++ engine for cross-language tests.
#include <cstdint>
#include <iostream>
#include <random>
#include <string>

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    try {
        std::size_t seed_end=0,count_end=0;
        const auto seed=std::stoull(argv[1],&seed_end);
        const auto count=std::stoull(argv[2],&count_end);
        if (seed_end != std::string(argv[1]).size() || count_end != std::string(argv[2]).size()) return 2;
        std::mt19937_64 engine(static_cast<std::uint64_t>(seed));
        for (std::uint64_t i=0;i<count;++i) std::cout << engine() << '\n';
        return std::cout ? 0 : 1;
    } catch (const std::exception&) { return 2; }
}

// Package scenario provides deterministic workload primitives.
package scenario

// MT is the 64-bit Mersenne Twister engine used by C++ std::mt19937_64.
// A generator has a single owner; concurrent calls require synchronization.
type MT struct {
	state [312]uint64
	index int
}

// New initializes an engine exactly as std::mt19937_64(seed).
func New(seed uint64) *MT {
	m := &MT{index: 312}
	m.state[0] = seed
	for i := 1; i < len(m.state); i++ {
		prev := m.state[i-1]
		m.state[i] = 6364136223846793005*(prev^(prev>>62)) + uint64(i)
	}
	return m
}

// Uint64 returns the next C++-compatible output.
func (m *MT) Uint64() uint64 {
	if m.index >= len(m.state) {
		for i := range m.state {
			x := (m.state[i] & 0xffffffff80000000) | (m.state[(i+1)%312] & 0x7fffffff)
			v := m.state[(i+156)%312] ^ (x >> 1)
			if x&1 != 0 {
				v ^= 0xb5026f5aa96619e9
			}
			m.state[i] = v
		}
		m.index = 0
	}
	x := m.state[m.index]
	m.index++
	x ^= (x >> 29) & 0x5555555555555555
	x ^= (x << 17) & 0x71d67fffeda60000
	x ^= (x << 37) & 0xfff7eee000000000
	x ^= x >> 43
	return x
}

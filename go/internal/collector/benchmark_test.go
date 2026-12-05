package collector

import (
	"fmt"
	"testing"
)

func BenchmarkSelector(b *testing.B) {
	for _, priority := range []bool{false, true} {
		for _, size := range []int{16, 256} {
			b.Run(fmt.Sprintf("priority=%t/items=%d", priority, size), func(b *testing.B) {
				items := make([]Item, size)
				for i := range items {
					items[i] = Item{Ticket: uint64(i + 1), Bytes: uint64(1 + i%8), Critical: i%5 == 0}
				}
				s := selector{priority: priority, quota: 4}
				b.ReportAllocs()
				for b.Loop() {
					i := s.choose(items, 4)
					if i < 0 {
						b.Fatal("fixture has no fitting item")
					}
					s.served(items[i].Critical)
				}
			})
		}
	}
}

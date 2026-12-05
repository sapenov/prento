package collector

import "testing"

// Keep this assertion synchronous so a failed fairness check leaves no waiters.
func TestMutationBulkOpportunity(t *testing.T) {
	s := selector{priority: true, quota: 1}
	items := []Item{{Ticket: 1, Bytes: 1, Critical: false}, {Ticket: 2, Bytes: 1, Critical: true}}
	if got := s.choose(items, 2); got != 1 {
		t.Fatalf("first choice = %d, want critical index 1", got)
	}
	s.served(true)
	if got := s.choose(items, 2); got != 0 {
		t.Fatalf("bulk opportunity missing: got index %d", got)
	}
}

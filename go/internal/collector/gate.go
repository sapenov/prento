// Package collector implements the collector's admission and service gate.
package collector

import (
	"context"
	"sync"
)

// Item identifies one collector-local request. Tickets must be unique while active.
type Item struct {
	Ticket   uint64
	Bytes    uint64
	Critical bool
}

// Snapshot is an atomic snapshot of collector gate metrics.
type Snapshot struct {
	Reserved, Peak, Limit, Admitted, AdmittedBytes, Completed, Failed uint64
	Waiting, Ready                                                    int
}

type selector struct {
	priority      bool
	quota, streak uint
}

func (s *selector) choose(items []Item, available uint64) int {
	first, critical, bulk := -1, -1, -1
	for i, item := range items {
		if item.Bytes > available {
			continue
		}
		if first < 0 {
			first = i
		}
		if item.Critical && critical < 0 {
			critical = i
		}
		if !item.Critical && bulk < 0 {
			bulk = i
		}
	}
	if !s.priority {
		return first
	}
	if s.streak >= s.quota && bulk >= 0 {
		return bulk
	}
	if critical >= 0 {
		return critical
	}
	return bulk
}

func (s *selector) served(critical bool) {
	if critical {
		if s.streak < s.quota {
			s.streak++
		}
	} else {
		s.streak = 0
	}
}

// Gate serializes selection, reservation accounting, and ready service.
type Gate struct {
	mu                                         sync.Mutex
	changed                                    chan struct{}
	admission, service                         selector
	waiting, ready                             []Item
	reserved, peak, limit                      uint64
	admitted, admittedBytes, completed, failed uint64
	busy, closed                               bool
	active                                     map[uint64]Item
}

func NewGate(limit uint64, priority bool, quota uint) *Gate {
	if limit == 0 || quota == 0 {
		panic("gate limit and quota must be positive")
	}
	return &Gate{changed: make(chan struct{}), admission: selector{priority: priority, quota: quota}, service: selector{priority: priority, quota: quota}, limit: limit, active: make(map[uint64]Item)}
}

// notify wakes all waiters; caller holds mu. A fresh channel prevents lost wakes.
func (g *Gate) notify() { close(g.changed); g.changed = make(chan struct{}) }

func remove(items []Item, ticket uint64) []Item {
	for i := range items {
		if items[i].Ticket == ticket {
			return append(items[:i], items[i+1:]...)
		}
	}
	panic("unknown gate waiter")
}

// Acquire waits for admission, bounded by ctx. Caller must Finish each success.
func (g *Gate) Acquire(ctx context.Context, item Item) bool {
	if item.Bytes == 0 {
		return false
	}
	g.mu.Lock()
	g.waiting = append(g.waiting, item)
	g.notify()
	for {
		if g.closed || ctx.Err() != nil {
			g.waiting = remove(g.waiting, item.Ticket)
			g.notify()
			g.mu.Unlock()
			return false
		}
		i := g.admission.choose(g.waiting, g.limit-g.reserved)
		if i >= 0 && g.waiting[i].Ticket == item.Ticket {
			if _, exists := g.active[item.Ticket]; exists {
				g.mu.Unlock()
				panic("duplicate active ticket")
			}
			g.waiting = remove(g.waiting, item.Ticket)
			g.reserved += item.Bytes
			if g.reserved > g.peak {
				g.peak = g.reserved
			}
			g.active[item.Ticket] = item
			g.admission.served(item.Critical)
			g.admitted++
			g.admittedBytes += item.Bytes
			g.notify()
			g.mu.Unlock()
			return true
		}
		changed := g.changed
		g.mu.Unlock()
		select {
		case <-changed:
		case <-ctx.Done():
		}
		g.mu.Lock()
	}
}

// Begin waits for the non-preemptive service turn, bounded by ctx.
func (g *Gate) Begin(ctx context.Context, item Item) bool {
	g.mu.Lock()
	g.ready = append(g.ready, item)
	g.notify()
	for {
		if g.closed || ctx.Err() != nil {
			g.ready = remove(g.ready, item.Ticket)
			g.notify()
			g.mu.Unlock()
			return false
		}
		i := g.service.choose(g.ready, g.limit)
		if !g.busy && i >= 0 && g.ready[i].Ticket == item.Ticket {
			g.ready = remove(g.ready, item.Ticket)
			g.busy = true
			g.service.served(item.Critical)
			g.notify()
			g.mu.Unlock()
			return true
		}
		changed := g.changed
		g.mu.Unlock()
		select {
		case <-changed:
		case <-ctx.Done():
		}
		g.mu.Lock()
	}
}

// Finish releases exactly one successful reservation and records its outcome.
func (g *Gate) Finish(item Item, success, started bool) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if active, ok := g.active[item.Ticket]; !ok || active != item {
		panic("unknown or mismatched reservation")
	}
	delete(g.active, item.Ticket)
	g.reserved -= item.Bytes
	if started {
		g.busy = false
	}
	if success {
		g.completed++
	} else {
		g.failed++
	}
	g.notify()
}

// Close rejects pending and future waits, and wakes them.
func (g *Gate) Close() { g.mu.Lock(); defer g.mu.Unlock(); g.closed = true; g.notify() }

func (g *Gate) Snapshot() Snapshot {
	g.mu.Lock()
	defer g.mu.Unlock()
	return Snapshot{Reserved: g.reserved, Peak: g.peak, Limit: g.limit, Admitted: g.admitted, AdmittedBytes: g.admittedBytes, Completed: g.completed, Failed: g.failed, Waiting: len(g.waiting), Ready: len(g.ready)}
}

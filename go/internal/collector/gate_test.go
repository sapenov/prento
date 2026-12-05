package collector

import (
	"context"
	"testing"
	"testing/synctest"
	"time"
)

func TestReservationTimeoutAndRelease(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		g := NewGate(64, false, 4)
		first := Item{Ticket: 1, Bytes: 64}
		if !g.Acquire(context.Background(), first) {
			t.Fatal("first reservation failed")
		}
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		result := make(chan bool, 1)
		go func() { result <- g.Acquire(ctx, Item{Ticket: 2, Bytes: 64}) }()
		synctest.Wait()
		if s := g.Snapshot(); s.Reserved != 64 || s.Peak != 64 || s.Waiting != 1 {
			t.Fatalf("blocked: %+v", s)
		}
		time.Sleep(time.Second)
		if <-result {
			t.Fatal("timed out request admitted")
		}
		if s := g.Snapshot(); s.Waiting != 0 || s.Reserved != 64 {
			t.Fatalf("after timeout: %+v", s)
		}
		g.Finish(first, true, false)
		if s := g.Snapshot(); s.Reserved != 0 || s.Completed != 1 || s.Admitted != 1 || s.AdmittedBytes != 64 {
			t.Fatalf("after finish: %+v", s)
		}
	})
}

func TestAdmissionFittingPriorityAndQuota(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		g := NewGate(3, true, 1)
		first := Item{Ticket: 1, Bytes: 3}
		if !g.Acquire(context.Background(), first) {
			t.Fatal("first")
		}
		results := make(chan Item, 3)
		queue := func(item Item) {
			go func() {
				if g.Acquire(context.Background(), item) {
					results <- item
				}
			}()
			synctest.Wait()
		}
		bulk := Item{Ticket: 2, Bytes: 2}
		critical1 := Item{Ticket: 3, Bytes: 1, Critical: true}
		critical2 := Item{Ticket: 4, Bytes: 1, Critical: true}
		queue(bulk)
		queue(critical1)
		queue(critical2)
		g.Finish(first, true, false)
		// Admission may grant two simultaneously; the quota makes the bulk next
		// after one critical. Observe membership before admitting the last item.
		synctest.Wait()
		if s := g.Snapshot(); s.Reserved != 3 || s.Waiting != 1 {
			t.Fatalf("unexpected admitted set: %+v", s)
		}
		a, b := <-results, <-results
		if !((a.Ticket == 2 && b.Ticket == 3) || (a.Ticket == 3 && b.Ticket == 2)) {
			t.Fatalf("quota admitted %v and %v", a, b)
		}
		g.Finish(bulk, true, false)
		if got := <-results; got != critical2 {
			t.Fatalf("last admitted: %+v", got)
		}
		g.Finish(critical1, true, false)
		g.Finish(critical2, true, false)
	})
}

func TestServicePriorityAndFIFO(t *testing.T) {
	for _, priority := range []bool{false, true} {
		t.Run(map[bool]string{false: "fifo", true: "priority"}[priority], func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				g := NewGate(3, priority, 4)
				first, bulk, critical := Item{Ticket: 1, Bytes: 1}, Item{Ticket: 2, Bytes: 1}, Item{Ticket: 3, Bytes: 1, Critical: true}
				for _, it := range []Item{first, bulk, critical} {
					if !g.Acquire(context.Background(), it) {
						t.Fatal("acquire")
					}
				}
				if !g.Begin(context.Background(), first) {
					t.Fatal("begin first")
				}
				results := make(chan Item, 2)
				for _, it := range []Item{bulk, critical} {
					it := it
					go func() {
						if g.Begin(context.Background(), it) {
							results <- it
						}
					}()
					synctest.Wait()
				}
				if s := g.Snapshot(); s.Ready != 2 {
					t.Fatalf("ready: %+v", s)
				}
				g.Finish(first, true, true)
				next := <-results
				want := bulk
				if priority {
					want = critical
				}
				if next != want {
					t.Fatalf("got %+v want %+v", next, want)
				}
				g.Finish(next, true, true)
				last := <-results
				g.Finish(last, true, true)
				if s := g.Snapshot(); s.Reserved != 0 || s.Completed != 3 || s.Failed != 0 {
					t.Fatalf("end: %+v", s)
				}
			})
		})
	}
}

func TestCloseWakesWaitersAndFailedBeginReleases(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		g := NewGate(2, false, 4)
		first, second, third := Item{Ticket: 1, Bytes: 1}, Item{Ticket: 2, Bytes: 1}, Item{Ticket: 3, Bytes: 1}
		if !g.Acquire(context.Background(), first) || !g.Acquire(context.Background(), second) || !g.Begin(context.Background(), first) {
			t.Fatal("setup")
		}
		a, b := make(chan bool, 1), make(chan bool, 1)
		go func() { a <- g.Begin(context.Background(), second) }()
		go func() { b <- g.Acquire(context.Background(), third) }()
		synctest.Wait()
		g.Close()
		if <-a || <-b {
			t.Fatal("closed gate accepted work")
		}
		g.Finish(second, false, false)
		g.Finish(first, false, true)
		if s := g.Snapshot(); s.Reserved != 0 || s.Waiting != 0 || s.Ready != 0 || s.Failed != 2 {
			t.Fatalf("closed: %+v", s)
		}
	})
}

func TestFIFOSkipsRequestsThatDoNotFit(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		g := NewGate(2, false, 4)
		first, held := Item{Ticket: 1, Bytes: 1}, Item{Ticket: 2, Bytes: 1}
		large, small := Item{Ticket: 3, Bytes: 2}, Item{Ticket: 4, Bytes: 1}
		if !g.Acquire(context.Background(), first) || !g.Acquire(context.Background(), held) {
			t.Fatal("setup")
		}
		result := make(chan Item, 2)
		for _, it := range []Item{large, small} {
			it := it
			go func() {
				if g.Acquire(context.Background(), it) {
					result <- it
				}
			}()
			synctest.Wait()
		}
		g.Finish(first, true, false)
		if got := <-result; got != small {
			t.Fatalf("got %+v, expected fitting request %+v", got, small)
		}
		g.Finish(small, true, false)
		g.Finish(held, true, false)
		if got := <-result; got != large {
			t.Fatalf("got %+v, expected remaining %+v", got, large)
		}
		g.Finish(large, true, false)
	})
}

func TestServiceQuotaOffersBulk(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		g := NewGate(3, true, 1)
		first, bulk, critical := Item{Ticket: 1, Bytes: 1, Critical: true}, Item{Ticket: 2, Bytes: 1}, Item{Ticket: 3, Bytes: 1, Critical: true}
		for _, it := range []Item{first, bulk, critical} {
			if !g.Acquire(context.Background(), it) {
				t.Fatal("acquire")
			}
		}
		if !g.Begin(context.Background(), first) {
			t.Fatal("begin")
		}
		result := make(chan Item, 2)
		for _, it := range []Item{bulk, critical} {
			it := it
			go func() {
				if g.Begin(context.Background(), it) {
					result <- it
				}
			}()
			synctest.Wait()
		}
		g.Finish(first, true, true)
		if got := <-result; got != bulk {
			t.Fatalf("expected bulk opportunity, got %+v", got)
		}
		g.Finish(bulk, true, true)
		if got := <-result; got != critical {
			t.Fatalf("expected critical, got %+v", got)
		}
		g.Finish(critical, true, true)
	})
}

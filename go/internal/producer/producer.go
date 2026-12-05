// Package producer schedules bounded producer queues and reports one outcome per item.
package producer

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"os"
	"sync"
	"sync/atomic"
	"time"

	"github.com/sapenov/prento/go/internal/events"
	"github.com/sapenov/prento/go/internal/scenario"
	"github.com/sapenov/prento/go/internal/wire"
)

type Config struct {
	Target, Admission, Output                                                            string
	DurationMS, Producers, QueueItems, TimeoutMS, CriticalBytes, BulkBytes, StartDelayMS int
	Rate, CriticalFraction, BurstFactor                                                  float64
	Seed                                                                                 uint64
}

func (c Config) validate() error {
	if math.IsNaN(c.Rate) || math.IsInf(c.Rate, 0) || c.Rate <= 0 || c.Rate > 1000000 || math.IsNaN(c.CriticalFraction) || math.IsInf(c.CriticalFraction, 0) || c.CriticalFraction < 0 || c.CriticalFraction > 1 {
		return errors.New("invalid rate/fraction")
	}
	if math.IsNaN(c.BurstFactor) || math.IsInf(c.BurstFactor, 0) || c.BurstFactor < 1 || c.BurstFactor > 100 {
		return errors.New("invalid burst-factor")
	}
	if c.Admission != "push" && c.Admission != "credit" {
		return errors.New("admission must be push or credit")
	}
	if c.DurationMS < 1 || c.DurationMS > 3600000 || c.Producers < 1 || c.Producers > 256 || c.QueueItems < 1 || c.QueueItems > 100000 || c.TimeoutMS < 1 || c.TimeoutMS > 60000 || c.CriticalBytes < 1 || c.CriticalBytes > 16777216 || c.BulkBytes < 1 || c.BulkBytes > 16777216 || c.StartDelayMS < 0 || c.StartDelayMS > 60000 {
		return errors.New("producer option out of range")
	}
	return nil
}

type queue struct {
	mu          sync.Mutex
	changed     *sync.Cond
	items       []wire.Header
	done        bool
	bytes, peak uint64
	events      *events.Recorder
}

func newQueue() *queue { q := &queue{}; q.changed = sync.NewCond(&q.mu); return q }
func (q *queue) push(h wire.Header, cap int) bool {
	q.mu.Lock()
	defer q.mu.Unlock()
	if len(q.items) >= cap {
		return false
	}
	q.items = append(q.items, h)
	q.bytes += uint64(h.Bytes)
	if q.bytes > q.peak {
		q.peak = q.bytes
	}
	q.events.Mark(h.ID, "enqueued", "")
	q.changed.Signal()
	return true
}
func (q *queue) pop() (wire.Header, bool) {
	q.mu.Lock()
	defer q.mu.Unlock()
	for len(q.items) == 0 && !q.done {
		q.changed.Wait()
	}
	if len(q.items) == 0 {
		return wire.Header{}, false
	}
	h := q.items[0]
	q.items = q.items[1:]
	q.bytes -= uint64(h.Bytes)
	q.events.Mark(h.ID, "dequeued", "")
	return h, true
}
func (q *queue) close() { q.mu.Lock(); q.done = true; q.changed.Broadcast(); q.mu.Unlock() }

type ledger struct {
	mu                         sync.Mutex
	out                        *bufio.Writer
	err                        error
	now                        func() uint64
	completed, failed, dropped atomic.Uint64
	events                     *events.Recorder
}

func (l *ledger) record(h wire.Header, worker int, sent uint64, status string) {
	end := l.now()
	l.events.Mark(h.ID, "terminal", status)
	wait := float64(0)
	if sent != 0 {
		wait = float64(sent-h.IntendedNS) / 1e6
	}
	class := "bulk"
	if h.Critical {
		class = "critical"
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.err == nil {
		_, l.err = fmt.Fprintf(l.out, "%d,%d,%s,%d,%d,%d,%d,%.6f,%.6f,%s\n", h.ID, worker, class, h.Bytes, h.IntendedNS, sent, end, float64(end-h.IntendedNS)/1e6, wait, status)
	}
}

// Run produces a bounded workload, drains its workers and emits a JSON summary.
// Timestamps use a per-run wall-clock anchor plus monotonic elapsed durations.
func Run(ctx context.Context, cfg Config, summary io.Writer) error {
	if err := cfg.validate(); err != nil {
		return err
	}
	if summary == nil {
		return errors.New("nil summary writer")
	}
	f, err := os.Create(cfg.Output)
	if err != nil {
		return err
	}
	defer f.Close()
	w := bufio.NewWriter(f)
	if _, err = fmt.Fprintln(w, "id,producer,class,bytes,intended_ns,send_ns,end_ns,latency_ms,producer_wait_ms,status"); err != nil {
		return err
	}
	origin := time.Now()
	base := uint64(origin.UnixNano())
	now := func() uint64 { return base + uint64(time.Since(origin).Nanoseconds()) }
	recorder := events.From(ctx)
	l := &ledger{out: w, now: now, events: recorder}
	queues := make([]*queue, cfg.Producers)
	var workers sync.WaitGroup
	for i := range queues {
		queues[i] = newQueue()
		queues[i].events = recorder
		workers.Add(1)
		go func(id int) { defer workers.Done(); worker(ctx, cfg, queues[id], l, id) }(i)
	}
	rng := scenario.New(cfg.Seed)
	startNS := now() + uint64(cfg.StartDelayMS)*1000000
	start := origin.Add(time.Duration(startNS - base))
	var offset, generated uint64
	duration := uint64(cfg.DurationMS) * 1000000
generate:
	for offset < duration && ctx.Err() == nil {
		intended := start.Add(time.Duration(offset))
		for {
			left := time.Until(intended)
			if left <= 0 {
				break
			}
			if left > 10*time.Millisecond {
				left = 10 * time.Millisecond
			}
			timer := time.NewTimer(left)
			select {
			case <-ctx.Done():
				if !timer.Stop() {
					select {
					case <-timer.C:
					default:
					}
				}
				break generate
			case <-timer.C:
			}
		}
		if ctx.Err() != nil {
			break
		}
		critical := rng.Uint64()%1000000 < uint64(cfg.CriticalFraction*1000000)
		generated++
		size := cfg.BulkBytes
		if critical {
			size = cfg.CriticalBytes
		}
		h := wire.Header{Type: wire.Announce, Critical: critical, Credit: cfg.Admission == "credit", ID: generated, Bytes: uint32(size), IntendedNS: startNS + offset}
		recorder.Scheduled(h.ID, intended)
		recorder.Mark(h.ID, "created", "")
		id := int((generated - 1) % uint64(cfg.Producers))
		if !queues[id].push(h, cfg.QueueItems) {
			l.dropped.Add(1)
			l.record(h, id, 0, "producer_drop")
		}
		multiplier := float64(1)
		ms := float64(offset) / 1e6
		if ms >= float64(cfg.DurationMS)*.3 && ms < float64(cfg.DurationMS)*.5 {
			multiplier = cfg.BurstFactor
		}
		offset += uint64(1e9 / (cfg.Rate * multiplier))
	}
	for _, q := range queues {
		q.close()
	}
	workers.Wait()
	if l.err != nil {
		return l.err
	}
	if err = w.Flush(); err != nil {
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	var peak uint64
	for _, q := range queues {
		peak += q.peak
	}
	result := struct {
		Generated uint64 `json:"generated"`
		Completed uint64 `json:"completed"`
		Failed    uint64 `json:"failed_unknown"`
		Dropped   uint64 `json:"producer_drop"`
		Peak      uint64 `json:"sum_per_producer_peak_queued_bytes"`
	}{generated, l.completed.Load(), l.failed.Load(), l.dropped.Load(), peak}
	if generated != result.Completed+result.Failed+result.Dropped {
		return errors.New("producer outcome accounting mismatch")
	}
	return json.NewEncoder(summary).Encode(result)
}

func worker(ctx context.Context, cfg Config, q *queue, l *ledger, id int) {
	var conn net.Conn
	closeConn := func() {
		if conn != nil {
			conn.Close()
			conn = nil
		}
	}
	defer closeConn()
	timeout := time.Duration(cfg.TimeoutMS) * time.Millisecond
	for {
		h, ok := q.pop()
		if !ok {
			return
		}
		var sent uint64
		err := ctx.Err()
		if err == nil {
			body := make([]byte, int(h.Bytes))
			for i := range body {
				body[i] = byte(h.ID % 251)
			}
			h.Hash = wire.Checksum(body)
			if conn == nil {
				d := net.Dialer{Timeout: timeout}
				// C++ checks stop before starting an item; an in-flight exchange
				// is allowed to finish or hit its deadline after shutdown.
				dialCtx, cancel := context.WithTimeout(context.Background(), timeout)
				conn, err = d.DialContext(dialCtx, "tcp4", cfg.Target)
				cancel()
			}
			if err == nil {
				sent = l.now()
				l.events.Mark(h.ID, "sent", "")
				err = send(conn, h, body, timeout)
			}
		}
		if err != nil {
			closeConn()
			l.failed.Add(1)
			l.record(h, id, sent, "failed_unknown")
		} else {
			l.completed.Add(1)
			l.record(h, id, sent, "completed")
		}
	}
}

func send(c net.Conn, h wire.Header, body []byte, timeout time.Duration) error {
	if err := c.SetWriteDeadline(time.Now().Add(timeout)); err != nil {
		return err
	}
	if err := wire.WriteHeader(c, h); err != nil {
		return err
	}
	if h.Credit {
		if err := c.SetReadDeadline(time.Now().Add(timeout)); err != nil {
			return err
		}
		grant, err := wire.ReadHeader(c)
		if err != nil {
			return err
		}
		if grant.Type != wire.Grant || grant.ID != h.ID || grant.Bytes != h.Bytes {
			return errors.New("invalid grant/rejection")
		}
	}
	if err := c.SetWriteDeadline(time.Now().Add(timeout)); err != nil {
		return err
	}
	n, err := c.Write(body)
	if err != nil {
		return err
	}
	if n != len(body) {
		return io.ErrShortWrite
	}
	if err := c.SetReadDeadline(time.Now().Add(timeout)); err != nil {
		return err
	}
	ack, err := wire.ReadHeader(c)
	if err != nil {
		return err
	}
	if ack.Type != wire.Ack || ack.ID != h.ID {
		return errors.New("batch not acknowledged")
	}
	return nil
}

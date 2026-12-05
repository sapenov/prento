package producer

import (
	"bufio"
	"bytes"
	"context"
	"encoding/csv"
	"encoding/json"
	"io"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"testing"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

func baseConfig(t *testing.T) Config {
	t.Helper()
	return Config{Admission: "push", Output: filepath.Join(t.TempDir(), "out.csv"), DurationMS: 30, Producers: 1, QueueItems: 8, TimeoutMS: 1000, CriticalBytes: 3, BulkBytes: 5, StartDelayMS: 0, Rate: 100, CriticalFraction: 1, BurstFactor: 1, Seed: 42}
}

// wirePeer verifies frames and returns matching ACKs; it speaks actual TCP.
func wirePeer(t *testing.T, credit bool) string {
	t.Helper()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { l.Close() })
	go func() {
		for {
			c, e := l.Accept()
			if e != nil {
				return
			}
			go func() {
				defer c.Close()
				for {
					h, e := wire.ReadHeader(c)
					if e != nil {
						return
					}
					if h.Type != wire.Announce || h.Credit != credit {
						return
					}
					if credit {
						g := h
						g.Type = wire.Grant
						if wire.WriteHeader(c, g) != nil {
							return
						}
					}
					body := make([]byte, h.Bytes)
					if _, e = io.ReadFull(c, body); e != nil {
						return
					}
					if wire.Checksum(body) != h.Hash {
						return
					}
					for _, b := range body {
						if b != byte(h.ID%251) {
							return
						}
					}
					h.Type = wire.Ack
					if wire.WriteHeader(c, h) != nil {
						return
					}
				}
			}()
		}
	}()
	return l.Addr().String()
}

func TestProducerCompletesPushAndCredit(t *testing.T) {
	for _, mode := range []string{"push", "credit"} {
		t.Run(mode, func(t *testing.T) {
			cfg := baseConfig(t)
			cfg.Admission = mode
			cfg.Target = wirePeer(t, mode == "credit")
			var summary bytes.Buffer
			if err := Run(context.Background(), cfg, &summary); err != nil {
				t.Fatal(err)
			}
			var got map[string]uint64
			if err := json.Unmarshal(summary.Bytes(), &got); err != nil {
				t.Fatal(err)
			}
			if got["generated"] != 3 || got["completed"] != 3 || got["failed_unknown"] != 0 || got["producer_drop"] != 0 {
				t.Fatalf("summary: %s", summary.String())
			}
			f, err := os.Open(cfg.Output)
			if err != nil {
				t.Fatal(err)
			}
			defer f.Close()
			rows, err := csv.NewReader(f).ReadAll()
			if err != nil {
				t.Fatal(err)
			}
			if len(rows) != 4 {
				t.Fatalf("expected header and 3 outcomes, got %v", rows)
			}
			for i, r := range rows[1:] {
				if r[0] != strconv.Itoa(i+1) || r[1] != "0" || r[2] != "critical" || r[3] != "3" || r[9] != "completed" {
					t.Fatalf("row %d: %v", i, r)
				}
			}
		})
	}
}

func TestProducerCancellationInterruptsScheduledWait(t *testing.T) {
	cfg := baseConfig(t)
	cfg.StartDelayMS = 5000
	cfg.Target = wirePeer(t, false)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	var summary bytes.Buffer
	go func() { done <- Run(ctx, cfg, &summary) }()
	time.Sleep(30 * time.Millisecond)
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("scheduled wait did not stop")
	}
	var got map[string]uint64
	if err := json.Unmarshal(summary.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got["generated"] != 0 {
		t.Fatalf("summary: %s", summary.String())
	}
}

func TestProducerReportsUnavailableOutput(t *testing.T) {
	cfg := baseConfig(t)
	cfg.Output = filepath.Join(t.TempDir(), "missing", "out.csv")
	if err := Run(context.Background(), cfg, io.Discard); err == nil {
		t.Fatal("missing output directory accepted")
	}
}

func TestProducerBackendLossIsUnknown(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	go func() {
		for {
			c, e := l.Accept()
			if e != nil {
				return
			}
			c.Close()
		}
	}()
	cfg := baseConfig(t)
	cfg.Target = l.Addr().String()
	var summary bytes.Buffer
	if err = Run(context.Background(), cfg, &summary); err != nil {
		t.Fatal(err)
	}
	var got map[string]uint64
	if err = json.Unmarshal(summary.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got["generated"] != 3 || got["failed_unknown"] != 3 || got["completed"] != 0 {
		t.Fatalf("summary: %s", summary.String())
	}
}

func TestProducerOverloadAccountsForEveryGeneratedItem(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	received := make(chan struct{})
	release := make(chan struct{})
	go func() {
		c, e := l.Accept()
		if e != nil {
			return
		}
		defer c.Close()
		for i := 0; ; i++ {
			h, e := wire.ReadHeader(c)
			if e != nil {
				return
			}
			body := make([]byte, h.Bytes)
			if _, e = io.ReadFull(c, body); e != nil {
				return
			}
			if i == 0 {
				close(received)
				<-release
			}
			h.Type = wire.Ack
			if wire.WriteHeader(c, h) != nil {
				return
			}
		}
	}()
	cfg := baseConfig(t)
	cfg.Target = l.Addr().String()
	cfg.Rate = 1000
	cfg.DurationMS = 40
	cfg.QueueItems = 1
	var summary bytes.Buffer
	done := make(chan error, 1)
	go func() { done <- Run(context.Background(), cfg, &summary) }()
	select {
	case <-received:
	case <-time.After(time.Second):
		t.Fatal("peer did not receive first batch")
	}
	time.Sleep(80 * time.Millisecond)
	close(release)
	select {
	case err = <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("producer did not drain")
	}
	var got map[string]uint64
	if err = json.Unmarshal(summary.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got["generated"] != 40 || got["producer_drop"] == 0 || got["failed_unknown"] != 0 || got["generated"] != got["producer_drop"]+got["completed"] {
		t.Fatalf("overload accounting: %s", summary.String())
	}
	f, err := os.Open(cfg.Output)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	rows, err := csv.NewReader(f).ReadAll()
	if err != nil {
		t.Fatal(err)
	}
	if len(rows) != 41 {
		t.Fatalf("got %d rows, expected header plus 40 terminal outcomes", len(rows))
	}
	ids := make(map[string]bool)
	for _, row := range rows[1:] {
		if ids[row[0]] {
			t.Fatalf("duplicate ID %s", row[0])
		}
		ids[row[0]] = true
	}
}

func TestCancellationLetsInflightFinishAndFailsQueuedItems(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	received := make(chan struct{})
	release := make(chan struct{})
	go func() {
		c, e := l.Accept()
		if e != nil {
			return
		}
		defer c.Close()
		h, e := wire.ReadHeader(c)
		if e != nil {
			return
		}
		body := make([]byte, h.Bytes)
		if _, e = io.ReadFull(c, body); e != nil {
			return
		}
		close(received)
		<-release
		h.Type = wire.Ack
		wire.WriteHeader(c, h)
	}()
	cfg := baseConfig(t)
	cfg.Target = l.Addr().String()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	// Fill and close the queue before starting the worker. Once the peer has
	// received item 1, items 2 and 3 are known to be queued without a timer.
	q := newQueue()
	for id := uint64(1); id <= 3; id++ {
		if !q.push(wire.Header{Type: wire.Announce, ID: id, Bytes: 3, IntendedNS: 1}, 3) {
			t.Fatal("could not prefill queue")
		}
	}
	q.close()
	var output bytes.Buffer
	records := &ledger{out: bufio.NewWriter(&output), now: func() uint64 { return 1000000 }}
	done := make(chan struct{})
	go func() { worker(ctx, cfg, q, records, 0); close(done) }()
	select {
	case <-received:
	case <-time.After(time.Second):
		t.Fatal("peer did not receive first batch")
	}
	cancel()
	close(release)
	select {
	case <-done:
	case <-time.After(2 * time.Second):
		t.Fatal("producer did not finish")
	}
	if err = records.out.Flush(); err != nil {
		t.Fatal(err)
	}
	if records.completed.Load() != 1 || records.failed.Load() != 2 || records.dropped.Load() != 0 {
		t.Fatalf("cancellation outcomes: %s", output.String())
	}
	rows, err := csv.NewReader(&output).ReadAll()
	if err != nil || len(rows) != 3 {
		t.Fatalf("outcomes: %v, %v", rows, err)
	}
	for i, want := range []string{"completed", "failed_unknown", "failed_unknown"} {
		if rows[i][0] != strconv.Itoa(i+1) || rows[i][9] != want {
			t.Fatalf("outcome %d: %v", i, rows[i])
		}
	}
}

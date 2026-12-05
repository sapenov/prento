package collector

import (
	"context"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

func reservePort(t *testing.T) int {
	t.Helper()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	p := l.Addr().(*net.TCPAddr).Port
	l.Close()
	return p
}

// The first backend ACK is held while later work is observed at the selected gate.
func TestCollectorNetworkSchedulingOrder(t *testing.T) {
	for _, stage := range []string{"admission", "service"} {
		for _, mode := range []string{"push", "credit"} {
			for _, policy := range []string{"fifo", "priority"} {
				t.Run(stage+"/"+mode+"/"+policy, func(t *testing.T) { testNetworkOrder(t, stage, mode, policy) })
			}
		}
	}
}

func testNetworkOrder(t *testing.T, stage, mode, policy string) {
	t.Helper()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	received := make(chan uint64, 3)
	backendErr := make(chan error, 1)
	release := make(chan struct{})
	var once sync.Once
	releaseFirst := func() { once.Do(func() { close(release) }) }
	defer releaseFirst()
	go func() {
		c, e := l.Accept()
		if e != nil {
			backendErr <- e
			return
		}
		defer c.Close()
		c.SetDeadline(time.Now().Add(8 * time.Second))
		for i := 0; i < 3; i++ {
			h, e := wire.ReadHeader(c)
			if e != nil {
				backendErr <- e
				return
			}
			body := make([]byte, h.Bytes)
			if _, e = io.ReadFull(c, body); e != nil {
				backendErr <- e
				return
			}
			received <- h.ID
			if i == 0 {
				<-release
			}
			h.Type = wire.Ack
			if e = wire.WriteHeader(c, h); e != nil {
				backendErr <- e
				return
			}
		}
		backendErr <- nil
	}()
	budget := uint64(64)
	if stage == "service" {
		budget = 192
	}
	addr, metrics := startConfiguredCollector(t, mode, policy, l.Addr().String(), budget, 4*time.Second)
	var clients []net.Conn
	defer func() {
		for _, c := range clients {
			c.Close()
		}
	}()
	body := []byte(strings.Repeat("a", 64))
	hash := wire.Checksum(body)
	announce := func(id uint64, critical bool, grantNow bool) net.Conn {
		c, e := net.Dial("tcp4", addr)
		if e != nil {
			t.Fatal(e)
		}
		clients = append(clients, c)
		c.SetDeadline(time.Now().Add(6 * time.Second))
		h := wire.Header{Type: wire.Announce, Critical: critical, Credit: mode == "credit", ID: id, Bytes: 64, Hash: hash}
		if e = wire.WriteHeader(c, h); e != nil {
			t.Fatal(e)
		}
		if mode == "credit" && grantNow {
			g, e := wire.ReadHeader(c)
			if e != nil || g.Type != wire.Grant || g.ID != id {
				t.Fatalf("grant: %+v %v", g, e)
			}
		}
		if mode == "push" || grantNow {
			if _, e = c.Write(body); e != nil {
				t.Fatal(e)
			}
		}
		return c
	}
	waitMetric := func(name string, count int) {
		deadline := time.Now().Add(3 * time.Second)
		for time.Now().Before(deadline) {
			resp, e := http.Get(metrics)
			if e == nil {
				raw, e := io.ReadAll(resp.Body)
				resp.Body.Close()
				if e == nil && strings.Contains(string(raw), fmt.Sprintf("%s %d\n", name, count)) {
					return
				}
			}
			time.Sleep(5 * time.Millisecond)
		}
		t.Fatalf("%s did not reach %d", name, count)
	}
	first := announce(1, false, true)
	select {
	case id := <-received:
		if id != 1 {
			t.Fatalf("first backend id %d", id)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("first batch not received")
	}
	metric := "prento_waiting_announcements"
	if stage == "service" {
		metric = "prento_ready_batches"
	}
	bulk := announce(2, false, stage == "service")
	waitMetric(metric, 1)
	critical := announce(3, true, stage == "service")
	waitMetric(metric, 2)
	results := make(chan error, 2)
	finish := func(c net.Conn, id uint64) {
		if mode == "credit" && stage == "admission" {
			g, e := wire.ReadHeader(c)
			if e != nil || g.Type != wire.Grant || g.ID != id {
				results <- fmt.Errorf("grant for %d: %+v %v", id, g, e)
				return
			}
			if _, e = c.Write(body); e != nil {
				results <- e
				return
			}
		}
		h, e := wire.ReadHeader(c)
		if e != nil || h.Type != wire.Ack || h.ID != id {
			results <- fmt.Errorf("ack for %d: %+v %v", id, h, e)
			return
		}
		results <- nil
	}
	go finish(bulk, 2)
	go finish(critical, 3)
	releaseFirst()
	if h, e := wire.ReadHeader(first); e != nil || h.Type != wire.Ack {
		t.Fatalf("first ACK: %+v %v", h, e)
	}
	want := []uint64{2, 3}
	if policy == "priority" {
		want = []uint64{3, 2}
	}
	for _, expected := range want {
		select {
		case id := <-received:
			if id != expected {
				t.Fatalf("backend order got %d, want %d", id, expected)
			}
		case <-time.After(5 * time.Second):
			t.Fatal("backend order timed out")
		}
	}
	for i := 0; i < 2; i++ {
		if e := <-results; e != nil {
			t.Fatal(e)
		}
	}
	if e := <-backendErr; e != nil {
		t.Fatal(e)
	}
}

// The sink is a wire-level peer; closing its listener and connections is owned by the test.
func startSink(t *testing.T) string {
	t.Helper()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { l.Close() })
	go func() {
		for {
			c, err := l.Accept()
			if err != nil {
				return
			}
			go func() {
				defer c.Close()
				for {
					h, err := wire.ReadHeader(c)
					if err != nil {
						return
					}
					if h.Type != wire.Announce || h.Credit || h.Bytes == 0 {
						return
					}
					body := make([]byte, h.Bytes)
					if _, err = io.ReadFull(c, body); err != nil || wire.Checksum(body) != h.Hash {
						return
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

func startCollector(t *testing.T, mode string) (string, string) {
	t.Helper()
	return startCollectorWithSink(t, mode, startSink(t))
}

func startCollectorWithSink(t *testing.T, mode, sink string) (string, string) {
	t.Helper()
	return startConfiguredCollector(t, mode, "fifo", sink, 64, 300*time.Millisecond)
}

func startConfiguredCollector(t *testing.T, mode, policy, sink string, budget uint64, timeout time.Duration) (string, string) {
	t.Helper()
	port, mp := reservePort(t), reservePort(t)
	for mp == port {
		mp = reservePort(t)
	}
	cfg := Config{Bind: "127.0.0.1", Port: port, MetricsPort: mp, Sink: sink, Admission: mode, Policy: policy, BufferBytes: budget, MaxBatchBytes: 64, Timeout: timeout, MaxClients: 16, PriorityQuota: 4}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- Run(ctx, cfg) }()
	t.Cleanup(func() {
		cancel()
		select {
		case err := <-done:
			if err != nil {
				t.Errorf("collector shutdown: %v", err)
			}
		case <-time.After(3 * time.Second):
			t.Error("collector did not stop")
		}
	})
	addr := fmt.Sprintf("127.0.0.1:%d", port)
	metrics := fmt.Sprintf("http://127.0.0.1:%d/metrics", mp)
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		c, err := net.DialTimeout("tcp4", addr, 50*time.Millisecond)
		if err == nil {
			c.Close()
			return addr, metrics
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("collector did not start")
	return "", ""
}

func TestBadBackendAckClosesConnectionAndNextBatchReconnects(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	go func() {
		for i := 0; i < 2; i++ {
			c, e := l.Accept()
			if e != nil {
				return
			}
			h, e := wire.ReadHeader(c)
			if e != nil {
				c.Close()
				return
			}
			body := make([]byte, h.Bytes)
			if _, e = io.ReadFull(c, body); e != nil {
				c.Close()
				return
			}
			h.Type = wire.Ack
			if i == 0 {
				h.ID++
			}
			wire.WriteHeader(c, h)
			c.Close()
		}
	}()
	addr, metrics := startCollectorWithSink(t, "push", l.Addr().String())
	for id := uint64(1); id <= 2; id++ {
		c, e := net.Dial("tcp4", addr)
		if e != nil {
			t.Fatal(e)
		}
		h := wire.Header{Type: wire.Announce, ID: id, Bytes: 3, Hash: 440920331}
		r := exchange(t, c, h, []byte("abc"))
		c.Close()
		want := wire.Reject
		if id == 2 {
			want = wire.Ack
		}
		if r.Type != want || r.ID != id {
			t.Fatalf("reply: %+v, want type %d id %d", r, want, id)
		}
	}
	resp, e := http.Get(metrics)
	if e != nil {
		t.Fatal(e)
	}
	defer resp.Body.Close()
	body, e := io.ReadAll(resp.Body)
	if e != nil {
		t.Fatal(e)
	}
	for _, want := range []string{"prento_completed_total 1\n", "prento_failed_total 1\n", "prento_reserved_bytes 0\n"} {
		if !strings.Contains(string(body), want) {
			t.Fatalf("missing %q in %s", want, body)
		}
	}
}

func TestCreditWithheldUntilReservationReleased(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	received := make(chan struct{})
	release := make(chan struct{})
	defer close(release)
	go func() {
		c, e := l.Accept()
		if e != nil {
			return
		}
		defer c.Close()
		for i := 0; i < 2; i++ {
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
	addr, _ := startCollectorWithSink(t, "credit", l.Addr().String())
	first, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer first.Close()
	body := []byte(strings.Repeat("a", 64))
	h1 := wire.Header{Type: wire.Announce, Credit: true, ID: 1, Bytes: 64, Hash: wire.Checksum(body)}
	first.SetDeadline(time.Now().Add(2 * time.Second))
	if err = wire.WriteHeader(first, h1); err != nil {
		t.Fatal(err)
	}
	if g, e := wire.ReadHeader(first); e != nil || g.Type != wire.Grant {
		t.Fatalf("first grant: %+v %v", g, e)
	}
	if _, err = first.Write(body); err != nil {
		t.Fatal(err)
	}
	select {
	case <-received:
	case <-time.After(time.Second):
		t.Fatal("sink did not receive first batch")
	}
	second, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer second.Close()
	h2 := wire.Header{Type: wire.Announce, Credit: true, ID: 2, Bytes: 64, Hash: wire.Checksum(body)}
	if err = wire.WriteHeader(second, h2); err != nil {
		t.Fatal(err)
	}
	second.SetReadDeadline(time.Now().Add(80 * time.Millisecond))
	if frame, readErr := wire.ReadHeader(second); readErr == nil {
		if frame.Type == wire.Grant && frame.ID == h2.ID {
			t.Fatal("grant issued while reservation was held")
		}
		t.Fatalf("unexpected frame while reservation was held: %+v", frame)
	} else if ne, ok := readErr.(net.Error); !ok || !ne.Timeout() {
		t.Fatalf("expected timeout while waiting for credit: %v", readErr)
	}
	// Release the first sink operation without closing the shared test channel twice.
	release <- struct{}{}
	if ack, e := wire.ReadHeader(first); e != nil || ack.Type != wire.Ack {
		t.Fatalf("first ACK: %+v %v", ack, e)
	}
	second.SetDeadline(time.Now().Add(2 * time.Second))
	g, e := wire.ReadHeader(second)
	if e != nil || g.Type != wire.Grant || g.ID != 2 {
		t.Fatalf("second grant: %+v %v", g, e)
	}
	if _, err = second.Write(body); err != nil {
		t.Fatal(err)
	}
	if ack, e := wire.ReadHeader(second); e != nil || ack.Type != wire.Ack {
		t.Fatalf("second ACK: %+v %v", ack, e)
	}
}

func exchange(t *testing.T, c net.Conn, h wire.Header, body []byte) wire.Header {
	t.Helper()
	c.SetDeadline(time.Now().Add(2 * time.Second))
	if err := wire.WriteHeader(c, h); err != nil {
		t.Fatal(err)
	}
	if h.Credit {
		grant, err := wire.ReadHeader(c)
		if err != nil || grant.Type != wire.Grant || grant.ID != h.ID || grant.Bytes != h.Bytes {
			t.Fatalf("grant: %+v, %v", grant, err)
		}
	}
	if _, err := c.Write(body); err != nil {
		t.Fatal(err)
	}
	r, err := wire.ReadHeader(c)
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func TestCollectorForwardsBothModesAndReusesIdleConnections(t *testing.T) {
	for _, mode := range []string{"push", "credit"} {
		t.Run(mode, func(t *testing.T) {
			addr, metrics := startCollector(t, mode)
			c, err := net.Dial("tcp4", addr)
			if err != nil {
				t.Fatal(err)
			}
			defer c.Close()
			for id := uint64(1); id <= 2; id++ {
				body := []byte("abc")
				h := wire.Header{Type: wire.Announce, Credit: mode == "credit", ID: id, Bytes: 3, Hash: 440920331}
				if reply := exchange(t, c, h, body); reply.Type != wire.Ack || reply.ID != id {
					t.Fatalf("reply: %+v", reply)
				}
				if id == 1 {
					time.Sleep(400 * time.Millisecond)
				}
			}
			resp, err := http.Get(metrics)
			if err != nil {
				t.Fatal(err)
			}
			defer resp.Body.Close()
			body, err := io.ReadAll(resp.Body)
			if err != nil {
				t.Fatal(err)
			}
			for _, want := range []string{"prento_reserved_bytes 0\n", "prento_admitted_total 2\n", "prento_completed_total 2\n", "prento_failed_total 0\n"} {
				if !strings.Contains(string(body), want) {
					t.Fatalf("missing %q in %s", want, body)
				}
			}
		})
	}
}

func TestCollectorRejectsCorruptionAndOversize(t *testing.T) {
	addr, _ := startCollector(t, "push")
	for _, tc := range []struct {
		name    string
		h       wire.Header
		payload []byte
	}{
		{"corrupt", wire.Header{Type: wire.Announce, ID: 1, Bytes: 3, Hash: 440920331}, []byte("abd")},
		{"oversize", wire.Header{Type: wire.Announce, ID: 2, Bytes: 65}, nil},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c, err := net.Dial("tcp4", addr)
			if err != nil {
				t.Fatal(err)
			}
			defer c.Close()
			c.SetDeadline(time.Now().Add(2 * time.Second))
			if err = wire.WriteHeader(c, tc.h); err != nil {
				t.Fatal(err)
			}
			if len(tc.payload) > 0 {
				if _, err = c.Write(tc.payload); err != nil {
					t.Fatal(err)
				}
			}
			reply, err := wire.ReadHeader(c)
			if err != nil || reply.Type != wire.Reject {
				t.Fatalf("reply: %+v, %v", reply, err)
			}
		})
	}
}

func TestStalledBodyReleasesReservation(t *testing.T) {
	addr, metrics := startCollector(t, "push")
	c, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	h := wire.Header{Type: wire.Announce, ID: 3, Bytes: 32}
	if err := wire.WriteHeader(c, h); err != nil {
		t.Fatal(err)
	}
	c.SetReadDeadline(time.Now().Add(2 * time.Second))
	reply, err := wire.ReadHeader(c)
	if err != nil || reply.Type != wire.Reject {
		t.Fatalf("stalled body: %+v, %v", reply, err)
	}
	resp, err := http.Get(metrics)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(resp.Body)
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{"prento_reserved_bytes 0\n", "prento_admitted_total 1\n", "prento_failed_total 1\n"} {
		if !strings.Contains(string(body), want) {
			t.Fatalf("missing %q in %s", want, body)
		}
	}
}

func TestListenerFailureCancelsBlockedBackend(t *testing.T) {
	front, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer front.Close()
	health, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer health.Close()
	sink, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer sink.Close()
	received := make(chan struct{})
	go func() {
		c, e := sink.Accept()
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
		io.Copy(io.Discard, c) // Do not ACK; wait for the collector to close.
	}()
	cfg := Config{Bind: "127.0.0.1", Port: front.Addr().(*net.TCPAddr).Port, MetricsPort: health.Addr().(*net.TCPAddr).Port, Sink: sink.Addr().String(), Admission: "push", Policy: "fifo", BufferBytes: 64, MaxBatchBytes: 64, Timeout: 10 * time.Second, MaxClients: 16, PriorityQuota: 4}
	done := make(chan error, 1)
	go func() { done <- serve(context.Background(), cfg, front, health) }()
	c, err := net.Dial("tcp4", front.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	h := wire.Header{Type: wire.Announce, ID: 1, Bytes: 3, Hash: 440920331}
	if err = wire.WriteHeader(c, h); err != nil {
		t.Fatal(err)
	}
	if _, err = c.Write([]byte("abc")); err != nil {
		t.Fatal(err)
	}
	select {
	case <-received:
	case <-time.After(2 * time.Second):
		t.Fatal("sink did not receive batch")
	}
	health.Close()
	select {
	case err := <-done:
		if err == nil {
			t.Error("listener failure returned nil")
		}
	case <-time.After(2 * time.Second):
		t.Error("collector did not cancel blocked backend")
	}
}

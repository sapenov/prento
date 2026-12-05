package collector

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"runtime"
	"runtime/pprof"
	"strings"
	"testing"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

//go:noinline
func leakProbeBlock(entered chan<- struct{}) {
	unreachable := make(chan struct{})
	close(entered)
	<-unreachable
}

// Exercise the profile in a subprocess so its intentional leak never affects
// the test process or subsequent tests.
func TestGoroutineLeakProfileDetectsStrandedWorker(t *testing.T) {
	if os.Getenv("PRENTO_LEAK_PROFILE_PROBE") == "1" {
		entered := make(chan struct{})
		go leakProbeBlock(entered)
		<-entered
		p := pprof.Lookup("goroutineleak")
		if p == nil {
			t.Fatal("goroutineleak profile unavailable")
		}
		deadline := time.Now().Add(3 * time.Second)
		for time.Now().Before(deadline) {
			runtime.Gosched()
			var out bytes.Buffer
			if err := p.WriteTo(&out, 1); err != nil {
				t.Fatal(err)
			}
			if strings.Contains(out.String(), "leakProbeBlock") {
				return
			}
		}
		t.Fatal("goroutineleak profile failed to detect blocked unreachable channel")
	}
	cmd := exec.Command(os.Args[0], "-test.run=^TestGoroutineLeakProfileDetectsStrandedWorker$", "-test.count=1")
	cmd.Env = append(os.Environ(), "PRENTO_LEAK_PROFILE_PROBE=1")
	if output, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("leak profile probe: %v\n%s", err, output)
	}
}

func TestCollectorOwnedGoroutinesExit(t *testing.T) {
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
	backend, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer backend.Close()
	received, backendDone := make(chan struct{}), make(chan error, 1)
	go func() {
		c, err := backend.Accept()
		if err != nil {
			backendDone <- err
			return
		}
		defer c.Close()
		h, err := wire.ReadHeader(c)
		if err != nil {
			backendDone <- err
			return
		}
		if _, err = io.CopyN(io.Discard, c, int64(h.Bytes)); err != nil {
			backendDone <- err
			return
		}
		close(received)
		_, err = io.Copy(io.Discard, c)
		backendDone <- err
	}()
	cfg := Config{Bind: "127.0.0.1", Port: front.Addr().(*net.TCPAddr).Port, MetricsPort: health.Addr().(*net.TCPAddr).Port, Sink: backend.Addr().String(), Admission: "push", Policy: "fifo", BufferBytes: 64, MaxBatchBytes: 64, Timeout: 10 * time.Second, MaxClients: 8, PriorityQuota: 4}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- serve(ctx, cfg, front, health) }()
	var clients []net.Conn
	defer func() {
		for _, c := range clients {
			_ = c.Close()
		}
	}()
	connect := func() net.Conn {
		c, e := net.Dial("tcp4", front.Addr().String())
		if e != nil {
			t.Fatal(e)
		}
		clients = append(clients, c)
		return c
	}
	send := func(c net.Conn, id uint64) {
		body := []byte(strings.Repeat("a", 64))
		h := wire.Header{Type: wire.Announce, ID: id, Bytes: 64, Hash: wire.Checksum(body)}
		if e := wire.WriteHeader(c, h); e != nil {
			t.Fatal(e)
		}
		if _, e := c.Write(body); e != nil {
			t.Fatal(e)
		}
	}
	active := connect()
	send(active, 1)
	select {
	case <-received:
	case <-time.After(2 * time.Second):
		t.Fatal("backend did not receive active batch")
	}
	waiter := connect()
	send(waiter, 2)
	_ = connect() // idle producer connection
	client := http.Client{Timeout: time.Second}
	metricsURL := fmt.Sprintf("http://%s/metrics", health.Addr().String())
	deadline := time.Now().Add(3 * time.Second)
	for {
		resp, e := client.Get(metricsURL)
		if e == nil {
			data, readErr := io.ReadAll(resp.Body)
			resp.Body.Close()
			if readErr == nil && strings.Contains(string(data), "prento_waiting_announcements 1\n") {
				break
			}
		}
		if time.Now().After(deadline) {
			t.Fatal("admission waiter did not appear")
		}
		time.Sleep(5 * time.Millisecond)
	}
	client.CloseIdleConnections()
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("collector: %v", err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("collector-owned sessions did not exit")
	}
	select {
	case err := <-backendDone:
		if err != nil {
			t.Fatalf("backend: %v", err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("backend connection was not closed")
	}
	// Detection only covers provably unreachable waits, not all live goroutines.
	// The explicit completion checks above cover reachable connections and waiters.
	p := pprof.Lookup("goroutineleak")
	if p == nil {
		t.Fatal("goroutineleak profile unavailable")
	}
	var out bytes.Buffer
	if err := p.WriteTo(&out, 1); err != nil {
		t.Fatal(err)
	}
	for _, frame := range []string{"collector.(*server).session", "collector.(*server).forward", "collector.serve.func"} {
		if strings.Contains(out.String(), frame) {
			t.Fatalf("stranded collector goroutine: %s", out.String())
		}
	}
}

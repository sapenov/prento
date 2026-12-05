package sink

import (
	"context"
	"io"
	"net"
	"testing"
	"testing/synctest"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

func config() Config {
	return Config{Bind: "127.0.0.1", Port: 9001, BytesPerSec: 1000000, MaxBatchBytes: 1024, SlowFactor: 10, SlowStartMS: 1000, OutageStartMS: 1000}
}

func startTestSink(t *testing.T, cfg Config) (string, context.CancelFunc, <-chan error) {
	t.Helper()
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- serve(ctx, ln, cfg) }()
	t.Cleanup(func() {
		cancel()
		if err := <-done; err != nil {
			t.Error(err)
		}
	})
	return ln.Addr().String(), cancel, done
}

func send(t *testing.T, c net.Conn, h wire.Header, body []byte) {
	t.Helper()
	if err := wire.WriteHeader(c, h); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Write(body); err != nil {
		t.Fatal(err)
	}
}

func TestSinkValidAndIdleConnection(t *testing.T) {
	addr, _, _ := startTestSink(t, config())
	c, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	body := []byte("abc")
	h := wire.Header{Type: wire.Announce, Critical: true, ID: 42, Bytes: uint32(len(body)), Hash: wire.Checksum(body), IntendedNS: 123}
	for i := 0; i < 2; i++ {
		if i == 1 {
			time.Sleep(1100 * time.Millisecond)
		}
		send(t, c, h, body)
		_ = c.SetReadDeadline(time.Now().Add(2 * time.Second))
		got, err := wire.ReadHeader(c)
		if err != nil {
			t.Fatal(err)
		}
		h.Type = wire.Ack
		if got != h {
			t.Fatalf("ack = %+v, want %+v", got, h)
		}
		h.Type = wire.Announce
	}
}

func TestSinkRejectsInvalidAndCorruptFrames(t *testing.T) {
	addr, _, _ := startTestSink(t, config())
	for name, h := range map[string]wire.Header{
		"credit":   {Type: wire.Announce, Credit: true, Bytes: 1},
		"control":  {Type: wire.Grant, Bytes: 1},
		"empty":    {Type: wire.Announce},
		"oversize": {Type: wire.Announce, Bytes: 1025},
		"checksum": {Type: wire.Announce, Bytes: 1, Hash: 0},
	} {
		t.Run(name, func(t *testing.T) {
			c, err := net.Dial("tcp4", addr)
			if err != nil {
				t.Fatal(err)
			}
			defer c.Close()
			if err := wire.WriteHeader(c, h); err != nil {
				t.Fatal(err)
			}
			if name == "checksum" {
				if _, err := c.Write([]byte{7}); err != nil {
					t.Fatal(err)
				}
			}
			_ = c.SetReadDeadline(time.Now().Add(2 * time.Second))
			if _, err := wire.ReadHeader(c); err == nil {
				t.Fatal("invalid batch acknowledged")
			} else if ne, ok := err.(net.Error); ok && ne.Timeout() {
				t.Fatalf("invalid batch connection remained open: %v", err)
			}
		})
	}
}

func TestPartialHeaderDeadline(t *testing.T) {
	addr, _, _ := startTestSink(t, config())
	c, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	if _, err = c.Write([]byte{'F'}); err != nil {
		t.Fatal(err)
	}
	_ = c.SetReadDeadline(time.Now().Add(3 * time.Second))
	var b [1]byte
	_, err = c.Read(b[:])
	if err != io.EOF {
		t.Fatalf("partial header: %v", err)
	}
}

func TestServiceTiming(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		cfg := config()
		cfg.BytesPerSec = 1000
		cfg.OutageStartMS = 0
		cfg.OutageMS = 20
		cfg.SlowStartMS = 10
		cfg.SlowMS = 30
		cfg.SlowFactor = 5
		start := time.Now()
		if err := simulateService(context.Background(), cfg, start, 10); err != nil {
			t.Fatal(err)
		}
		if elapsed := time.Since(start); elapsed != 70*time.Millisecond {
			t.Fatalf("elapsed %s, want 70ms", elapsed)
		}
	})
}

func TestServiceCancellation(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		cfg := config()
		cfg.BytesPerSec = 1
		ctx, cancel := context.WithCancel(context.Background())
		done := make(chan error, 1)
		go func() { done <- simulateService(ctx, cfg, time.Now(), 10) }()
		synctest.Wait()
		cancel()
		if err := <-done; err != context.Canceled {
			t.Fatalf("cancellation: %v", err)
		}
	})
}

func TestCancellationInterruptsIdleAndService(t *testing.T) {
	cfg := config()
	cfg.BytesPerSec = 1
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	service := make(chan struct{}, 1)
	done := make(chan error, 1)
	go func() { done <- serveWithService(ctx, ln, cfg, service) }()
	t.Cleanup(func() {
		cancel()
		if err := <-done; err != nil {
			t.Error(err)
		}
	})
	addr := ln.Addr().String()
	idle, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer idle.Close()
	active, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer active.Close()
	body := []byte("a")
	send(t, active, wire.Header{Type: wire.Announce, Bytes: 1, Hash: wire.Checksum(body)}, body)
	waitForService(t, service)
	cancel()
	for _, c := range []net.Conn{idle, active} {
		_ = c.SetReadDeadline(time.Now().Add(2 * time.Second))
		if _, err := wire.ReadHeader(c); err == nil {
			t.Fatal("unexpected acknowledgement")
		}
	}
}

func waitForService(t *testing.T, service chan struct{}) {
	t.Helper()
	deadline := time.Now().Add(2 * time.Second)
	for len(service) == 0 {
		if time.Now().After(deadline) {
			t.Fatal("batch did not enter service")
		}
		time.Sleep(time.Millisecond)
	}
}

func TestListenerFailureCancelsActiveService(t *testing.T) {
	cfg := config()
	cfg.BytesPerSec = 0.1
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	service := make(chan struct{}, 1)
	done := make(chan error, 1)
	go func() { done <- serveWithService(ctx, ln, cfg, service) }()
	c, err := net.Dial("tcp4", ln.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	body := []byte("a")
	send(t, c, wire.Header{Type: wire.Announce, Bytes: 1, Hash: wire.Checksum(body)}, body)
	waitForService(t, service)
	if err := ln.Close(); err != nil {
		t.Fatal(err)
	}
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("expected listener failure")
		}
	case <-time.After(time.Second):
		t.Fatal("listener failure left active service blocked")
	}
}

func TestServiceSerializesConnections(t *testing.T) {
	cfg := config()
	cfg.BytesPerSec = 500
	addr, _, _ := startTestSink(t, cfg)
	a, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer a.Close()
	b, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer b.Close()
	body := make([]byte, 50)
	h := wire.Header{Type: wire.Announce, Bytes: uint32(len(body)), Hash: wire.Checksum(body)}
	start := time.Now()
	send(t, a, h, body)
	send(t, b, h, body)
	for _, c := range []net.Conn{a, b} {
		_ = c.SetReadDeadline(time.Now().Add(3 * time.Second))
		ack, err := wire.ReadHeader(c)
		if err != nil || ack.Type != wire.Ack {
			t.Fatalf("ack: %+v, %v", ack, err)
		}
	}
	if elapsed := time.Since(start); elapsed < 180*time.Millisecond {
		t.Fatalf("service overlapped: %s", elapsed)
	}
}

func TestClientLimit(t *testing.T) {
	addr, _, _ := startTestSink(t, config())
	var held []net.Conn
	defer func() {
		for _, c := range held {
			_ = c.Close()
		}
	}()
	body := []byte{42}
	h := wire.Header{Type: wire.Announce, Bytes: 1, Hash: wire.Checksum(body)}
	for i := 0; i < 128; i++ {
		c, err := net.Dial("tcp4", addr)
		if err != nil {
			t.Fatal(err)
		}
		held = append(held, c)
		send(t, c, h, body)
		_ = c.SetReadDeadline(time.Now().Add(2 * time.Second))
		if _, err := wire.ReadHeader(c); err != nil {
			t.Fatalf("client %d: %v", i, err)
		}
	}
	extra, err := net.Dial("tcp4", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer extra.Close()
	_ = extra.SetReadDeadline(time.Now().Add(2 * time.Second))
	var b [1]byte
	if _, err := extra.Read(b[:]); err != io.EOF {
		t.Fatalf("129th client: %v", err)
	}
}

func TestConfigValidation(t *testing.T) {
	for name, change := range map[string]func(*Config){"port": func(c *Config) { c.Port = 0 }, "rate": func(c *Config) { c.BytesPerSec = 0 }, "batch": func(c *Config) { c.MaxBatchBytes = 0 }, "factor": func(c *Config) { c.SlowFactor = .5 }, "interval": func(c *Config) { c.OutageMS = -1 }} {
		t.Run(name, func(t *testing.T) {
			cfg := config()
			change(&cfg)
			if err := validate(cfg); err == nil {
				t.Fatal("invalid config accepted")
			}
		})
	}
}

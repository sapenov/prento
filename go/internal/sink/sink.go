// Package sink implements the serialized simulated Prento backend.
package sink

import (
	"context"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"strconv"
	"sync"
	"time"

	"github.com/sapenov/prento/go/internal/events"
	"github.com/sapenov/prento/go/internal/wire"
)

type Config struct {
	Bind                                                     string
	Port                                                     int
	BytesPerSec                                              float64
	MaxBatchBytes                                            uint64
	SlowFactor, SlowStartMS, SlowMS, OutageStartMS, OutageMS float64
}

func validate(c Config) error {
	if ip := net.ParseIP(c.Bind); ip == nil || ip.To4() == nil {
		return errors.New("invalid IPv4 bind address")
	}
	if c.Port < 1 || c.Port > 65535 || c.MaxBatchBytes == 0 || c.MaxBatchBytes > 1073741824 {
		return errors.New("invalid sink port or batch size")
	}
	for _, v := range []float64{c.BytesPerSec, c.SlowFactor, c.SlowStartMS, c.SlowMS, c.OutageStartMS, c.OutageMS} {
		if math.IsNaN(v) || math.IsInf(v, 0) {
			return errors.New("non-finite sink configuration")
		}
	}
	if c.BytesPerSec <= 0 || c.SlowFactor < 1 || c.SlowStartMS < 0 || c.SlowMS < 0 || c.OutageStartMS < 0 || c.OutageMS < 0 {
		return errors.New("invalid sink rate or interval")
	}
	return nil
}

// Run owns the listener and all accepted sessions until ctx is cancelled.
// Cancellation is a normal shutdown and returns nil.
func Run(ctx context.Context, cfg Config) error {
	if err := validate(cfg); err != nil {
		return err
	}
	ln, err := net.Listen("tcp4", net.JoinHostPort(cfg.Bind, strconv.Itoa(cfg.Port)))
	if err != nil {
		return err
	}
	return serve(ctx, ln, cfg)
}

func serve(ctx context.Context, ln net.Listener, cfg Config) error {
	return serveWithService(ctx, ln, cfg, make(chan struct{}, 1))
}

func serveWithService(ctx context.Context, ln net.Listener, cfg Config, service chan struct{}) error {
	ctx, cancel := context.WithCancel(ctx)
	start := time.Now()
	var mu sync.Mutex
	peers := make(map[net.Conn]struct{})
	var sessions sync.WaitGroup
	stopWatcher := make(chan struct{})
	watchDone := make(chan struct{})
	go func() {
		defer close(watchDone)
		select {
		case <-ctx.Done():
			_ = ln.Close()
			mu.Lock()
			for c := range peers {
				_ = c.Close()
			}
			mu.Unlock()
		case <-stopWatcher:
		}
	}()
	defer func() {
		cancel()
		close(stopWatcher)
		<-watchDone
		_ = ln.Close()
		mu.Lock()
		for c := range peers {
			_ = c.Close()
		}
		mu.Unlock()
		sessions.Wait()
	}()
	for {
		conn, err := ln.Accept()
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return fmt.Errorf("sink accept: %w", err)
		}
		mu.Lock()
		if ctx.Err() != nil || len(peers) >= 128 {
			mu.Unlock()
			_ = conn.Close()
			continue
		}
		peers[conn] = struct{}{}
		sessions.Add(1)
		mu.Unlock()
		go func() {
			defer sessions.Done()
			defer func() { _ = conn.Close(); mu.Lock(); delete(peers, conn); mu.Unlock() }()
			handle(ctx, conn, cfg, start, service)
		}()
	}
}

func handle(ctx context.Context, c net.Conn, cfg Config, start time.Time, service chan struct{}) {
	for ctx.Err() == nil {
		// An idle session has no deadline. Once the first byte arrives, the
		// remainder of the header must complete within the frame deadline.
		_ = c.SetReadDeadline(time.Time{})
		var b [wire.HeaderSize]byte
		if _, err := io.ReadFull(c, b[:1]); err != nil {
			return
		}
		_ = c.SetReadDeadline(time.Now().Add(time.Second))
		if _, err := io.ReadFull(c, b[1:]); err != nil {
			return
		}
		h, err := wire.Decode(b[:])
		if err != nil || h.Type != wire.Announce || h.Credit || h.Bytes == 0 || uint64(h.Bytes) > cfg.MaxBatchBytes {
			return
		}
		body := make([]byte, int(h.Bytes))
		_ = c.SetReadDeadline(time.Now().Add(time.Second))
		if _, err := io.ReadFull(c, body); err != nil || wire.Checksum(body) != h.Hash {
			return
		}
		select {
		case service <- struct{}{}:
		case <-ctx.Done():
			return
		}
		if ctx.Err() != nil {
			<-service
			return
		}
		err = simulateService(ctx, cfg, start, h.Bytes)
		if err == nil {
			events.From(ctx).Mark(h.ID, "sink_completed", "")
			h.Type = wire.Ack
			_ = c.SetWriteDeadline(time.Now().Add(time.Second))
			err = wire.WriteHeader(c, h)
		}
		<-service
		if err != nil {
			return
		}
	}
}

func simulateService(ctx context.Context, cfg Config, start time.Time, bytes uint32) error {
	elapsed := float64(time.Since(start)) / float64(time.Millisecond)
	if elapsed >= cfg.OutageStartMS && elapsed < cfg.OutageStartMS+cfg.OutageMS {
		if err := pause(ctx, cfg.OutageStartMS+cfg.OutageMS-elapsed); err != nil {
			return err
		}
	}
	elapsed = float64(time.Since(start)) / float64(time.Millisecond)
	multiplier := 1.0
	if elapsed >= cfg.SlowStartMS && elapsed < cfg.SlowStartMS+cfg.SlowMS {
		multiplier = cfg.SlowFactor
	}
	return pause(ctx, 1000*float64(bytes)/cfg.BytesPerSec*multiplier)
}

func pause(ctx context.Context, ms float64) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	if ms <= 0 {
		return nil
	}
	// Clamp durations that cannot be represented; cancellation remains responsive.
	ns := ms * float64(time.Millisecond)
	if math.IsInf(ns, 0) || ns >= float64(math.MaxInt64-1024) {
		ns = float64(math.MaxInt64 - 1024)
	}
	timer := time.NewTimer(time.Duration(ns))
	defer timer.Stop()
	select {
	case <-timer.C:
		return ctx.Err()
	case <-ctx.Done():
		return ctx.Err()
	}
}

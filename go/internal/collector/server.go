package collector

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strconv"
	"sync"
	"sync/atomic"
	"time"

	"github.com/sapenov/prento/go/internal/events"
	"github.com/sapenov/prento/go/internal/wire"
)

// Config contains the C++ collector options, with timeout expressed as a duration.
type Config struct {
	Bind                       string
	Port, MetricsPort          int
	Sink                       string
	Admission, Policy          string
	BufferBytes, MaxBatchBytes uint64
	Timeout                    time.Duration
	MaxClients                 int
	PriorityQuota              uint
}

func (c Config) validate() error {
	ip := net.ParseIP(c.Bind)
	if ip == nil || ip.To4() == nil || c.Port < 1 || c.Port > 65535 || c.MetricsPort < 1 || c.MetricsPort > 65535 {
		return errors.New("invalid IPv4 bind address or port")
	}
	if c.BufferBytes == 0 || c.BufferBytes > 1073741824 || c.MaxBatchBytes == 0 || c.MaxBatchBytes > c.BufferBytes {
		return errors.New("invalid buffer/batch sizes")
	}
	if c.Admission != "push" && c.Admission != "credit" {
		return errors.New("admission must be push or credit")
	}
	if c.Policy != "fifo" && c.Policy != "priority" {
		return errors.New("policy must be fifo or priority")
	}
	if c.Timeout < time.Millisecond || c.Timeout > 60*time.Second || c.MaxClients < 1 || c.MaxClients > 1024 || c.PriorityQuota < 1 || c.PriorityQuota > 1000 {
		return errors.New("invalid timeout, client limit or priority quota")
	}
	return nil
}

type server struct {
	cfg     Config
	gate    *Gate
	tickets atomic.Uint64
	mu      sync.Mutex
	peers   map[net.Conn]struct{}
	wg      sync.WaitGroup
	// Only a session holding the gate's single service slot touches backend.
	backend       net.Conn
	backendCancel func() bool
}

// Run serves until ctx is cancelled or a listener fails; it joins all sessions.
func Run(ctx context.Context, cfg Config) error {
	if err := cfg.validate(); err != nil {
		return err
	}
	l, err := net.Listen("tcp4", net.JoinHostPort(cfg.Bind, strconv.Itoa(cfg.Port)))
	if err != nil {
		return err
	}
	defer l.Close()
	health, err := net.Listen("tcp4", net.JoinHostPort(cfg.Bind, strconv.Itoa(cfg.MetricsPort)))
	if err != nil {
		return err
	}
	defer health.Close()
	return serve(ctx, cfg, l, health)
}

func serve(parent context.Context, cfg Config, l, health net.Listener) error {
	ctx, cancel := context.WithCancel(parent)
	defer cancel()
	s := &server{cfg: cfg, gate: NewGate(cfg.BufferBytes, cfg.Policy == "priority", cfg.PriorityQuota), peers: make(map[net.Conn]struct{})}
	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/plain")
		switch {
		case r.Method == http.MethodGet && r.URL.RequestURI() == "/metrics":
			fmt.Fprint(w, s.metrics())
		case r.Method == http.MethodGet && (r.URL.RequestURI() == "/readyz" || r.URL.RequestURI() == "/livez"):
			fmt.Fprint(w, "ok\n")
		default:
			w.WriteHeader(http.StatusNotFound)
			fmt.Fprint(w, "not found\n")
		}
	})
	httpServer := &http.Server{Handler: mux, ReadHeaderTimeout: 200 * time.Millisecond}
	healthErr := make(chan error, 1)
	go func() { healthErr <- httpServer.Serve(health); l.Close() }()
	stop := context.AfterFunc(ctx, func() {
		l.Close()
		s.gate.Close()
		httpServer.Close()
		s.mu.Lock()
		for c := range s.peers {
			c.Close()
		}
		s.mu.Unlock()
	})
	var acceptErr error
	for {
		c, e := l.Accept()
		if e != nil {
			acceptErr = e
			break
		}
		s.mu.Lock()
		if ctx.Err() != nil || len(s.peers) >= cfg.MaxClients {
			s.mu.Unlock()
			c.Close()
			continue
		}
		s.peers[c] = struct{}{}
		s.wg.Add(1)
		s.mu.Unlock()
		go func() {
			defer s.wg.Done()
			defer c.Close()
			defer func() { s.mu.Lock(); delete(s.peers, c); s.mu.Unlock() }()
			s.session(ctx, c)
		}()
	}
	cancel()
	stop()
	s.gate.Close()
	httpServer.Close()
	s.mu.Lock()
	for c := range s.peers {
		c.Close()
	}
	s.mu.Unlock()
	s.wg.Wait()
	if s.backend != nil {
		s.backend.Close()
		s.backendCancel()
	}
	he := <-healthErr
	if parent.Err() != nil {
		return nil
	}
	if he != nil && !errors.Is(he, http.ErrServerClosed) {
		return he
	}
	return acceptErr
}

func (s *server) metrics() string {
	m := s.gate.Snapshot()
	return fmt.Sprintf("prento_reserved_bytes %d\nprento_reserved_peak_bytes %d\nprento_buffer_limit_bytes %d\nprento_admitted_total %d\nprento_admitted_bytes_total %d\nprento_completed_total %d\nprento_failed_total %d\nprento_waiting_announcements %d\nprento_ready_batches %d\n", m.Reserved, m.Peak, m.Limit, m.Admitted, m.AdmittedBytes, m.Completed, m.Failed, m.Waiting, m.Ready)
}

// nextHeader permits idle persistent connections; its timeout begins at first byte.
func nextHeader(c net.Conn, timeout time.Duration) (wire.Header, error) {
	var b [wire.HeaderSize]byte
	if err := c.SetReadDeadline(time.Time{}); err != nil {
		return wire.Header{}, err
	}
	if _, err := io.ReadFull(c, b[:1]); err != nil {
		return wire.Header{}, err
	}
	if err := c.SetReadDeadline(time.Now().Add(timeout)); err != nil {
		return wire.Header{}, err
	}
	if _, err := io.ReadFull(c, b[1:]); err != nil {
		return wire.Header{}, err
	}
	return wire.Decode(b[:])
}

func writeHeader(c net.Conn, h wire.Header, timeout time.Duration) error {
	if err := c.SetWriteDeadline(time.Now().Add(timeout)); err != nil {
		return err
	}
	return wire.WriteHeader(c, h)
}

func (s *server) session(ctx context.Context, c net.Conn) {
	for ctx.Err() == nil {
		h, err := nextHeader(c, s.cfg.Timeout)
		if err != nil {
			return
		}
		if h.Type != wire.Announce || h.Bytes == 0 || uint64(h.Bytes) > s.cfg.MaxBatchBytes || h.Credit != (s.cfg.Admission == "credit") {
			h.Type = wire.Reject
			writeHeader(c, h, s.cfg.Timeout)
			return
		}
		item := Item{Ticket: s.tickets.Add(1), Bytes: uint64(h.Bytes), Critical: h.Critical}
		acquireCtx, cancel := context.WithTimeout(ctx, s.cfg.Timeout)
		ok := s.gate.Acquire(acquireCtx, item)
		cancel()
		if !ok {
			h.Type = wire.Reject
			writeHeader(c, h, s.cfg.Timeout)
			return
		}
		started, success := s.process(ctx, c, h, item)
		s.gate.Finish(item, success, started)
		if success {
			h.Type = wire.Ack
		} else {
			h.Type = wire.Reject
		}
		if writeHeader(c, h, s.cfg.Timeout) != nil || !success {
			return
		}
	}
}

func (s *server) process(ctx context.Context, c net.Conn, h wire.Header, item Item) (bool, bool) {
	if h.Credit {
		grant := h
		grant.Type = wire.Grant
		if writeHeader(c, grant, s.cfg.Timeout) != nil {
			return false, false
		}
	}
	body := make([]byte, int(h.Bytes))
	if c.SetReadDeadline(time.Now().Add(s.cfg.Timeout)) != nil {
		return false, false
	}
	if _, err := io.ReadFull(c, body); err != nil {
		return false, false
	}
	events.From(ctx).Mark(h.ID, "received", "")
	if wire.Checksum(body) != h.Hash {
		return false, false
	}
	beginCtx, cancel := context.WithTimeout(ctx, s.cfg.Timeout)
	started := s.gate.Begin(beginCtx, item)
	cancel()
	if !started {
		return false, false
	}
	return true, s.forward(ctx, h, body)
}

func (s *server) forward(ctx context.Context, h wire.Header, body []byte) bool {
	if s.backend == nil {
		dialer := net.Dialer{Timeout: s.cfg.Timeout}
		c, err := dialer.DialContext(ctx, "tcp4", s.cfg.Sink)
		if err != nil {
			return false
		}
		s.backend = c
		s.backendCancel = context.AfterFunc(ctx, func() { c.Close() })
	}
	c := s.backend
	h.Credit = false
	err := writeHeader(c, h, s.cfg.Timeout)
	if err == nil {
		err = c.SetWriteDeadline(time.Now().Add(s.cfg.Timeout))
	}
	if err == nil {
		var n int
		n, err = c.Write(body)
		if err == nil && n != len(body) {
			err = io.ErrShortWrite
		}
	}
	if err == nil {
		err = c.SetReadDeadline(time.Now().Add(s.cfg.Timeout))
	}
	var reply wire.Header
	if err == nil {
		reply, err = wire.ReadHeader(c)
	}
	if err == nil && reply.Type == wire.Ack && reply.ID == h.ID {
		return true
	}
	c.Close()
	s.backendCancel()
	s.backend = nil
	s.backendCancel = nil
	return false
}

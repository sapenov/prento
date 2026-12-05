//go:build linux

// Package events records optional, bounded Linux CLOCK_MONOTONIC event traces.
package events

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

const maxEvents = 1000000

type event struct {
	SchemaVersion int    `json:"schema_version"`
	RecordType    string `json:"record_type"`
	Role          string `json:"role"`
	PID           int    `json:"pid"`
	ID            uint64 `json:"id"`
	Stage         string `json:"stage"`
	MonotonicNS   uint64 `json:"monotonic_ns"`
	UncertaintyNS uint64 `json:"uncertainty_ns,omitempty"`
	Outcome       string `json:"outcome,omitempty"`
}

type trailer struct {
	SchemaVersion int    `json:"schema_version"`
	RecordType    string `json:"record_type"`
	Role          string `json:"role"`
	PID           int    `json:"pid"`
	Clock         string `json:"clock"`
	TimeNamespace string `json:"time_namespace"`
	EventCount    int    `json:"event_count"`
	Overflow      bool   `json:"overflow"`
	ClockError    bool   `json:"clock_error"`
	Complete      bool   `json:"complete"`
}

type Recorder struct {
	mu         sync.Mutex
	f          *os.File
	role       string
	pid        int
	limit      int
	items      []event
	overflow   bool
	clockError bool
}

type contextKey struct{}

// WithRecorder binds the process-owned recorder to component contexts.
func WithRecorder(ctx context.Context, r *Recorder) context.Context {
	if r == nil {
		return ctx
	}
	return context.WithValue(ctx, contextKey{}, r)
}

func From(ctx context.Context) *Recorder {
	r, _ := ctx.Value(contextKey{}).(*Recorder)
	return r
}

// Start returns nil when disabled. Existing output files are never overwritten.
func Start(dir, role string) (*Recorder, error) {
	if dir == "" {
		return nil, nil
	}
	return newRecorder(dir, role, maxEvents)
}

func newRecorder(dir, role string, limit int) (*Recorder, error) {
	if role != "producer" && role != "collector" && role != "sink" {
		return nil, errors.New("invalid event recorder role")
	}
	if limit < 1 {
		return nil, errors.New("invalid event capacity")
	}
	if err := os.MkdirAll(dir, 0755); err != nil {
		return nil, err
	}
	pid := os.Getpid()
	path := filepath.Join(dir, fmt.Sprintf("%s-%d-events.jsonl", role, pid))
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0644)
	if err != nil {
		return nil, err
	}
	return &Recorder{f: f, role: role, pid: pid, limit: limit}, nil
}

func monotonicNS() (uint64, error) {
	var ts syscall.Timespec
	_, _, errno := syscall.Syscall(syscall.SYS_CLOCK_GETTIME, uintptr(1), uintptr(unsafe.Pointer(&ts)), 0)
	if errno != 0 {
		return 0, errno
	}
	if ts.Sec < 0 || ts.Nsec < 0 || ts.Nsec >= 1e9 || uint64(ts.Sec) > (math.MaxUint64-uint64(ts.Nsec))/1000000000 {
		return 0, errors.New("invalid monotonic clock value")
	}
	return uint64(ts.Sec)*1000000000 + uint64(ts.Nsec), nil
}

func (r *Recorder) add(id uint64, stage, outcome string, ns, uncertainty uint64, clockErr error) {
	if r == nil {
		return
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if clockErr != nil {
		r.clockError = true
		return
	}
	if len(r.items) >= r.limit {
		r.overflow = true
		return
	}
	r.items = append(r.items, event{SchemaVersion: 1, RecordType: "event", Role: r.role, PID: r.pid, ID: id, Stage: stage, MonotonicNS: ns, UncertaintyNS: uncertainty, Outcome: outcome})
}

// Mark samples the actual time of a stage. It is a no-op on a nil recorder.
func (r *Recorder) Mark(id uint64, stage, outcome string) {
	if r == nil {
		return
	}
	ns, err := monotonicNS()
	r.add(id, stage, outcome, ns, 0, err)
}

// Scheduled maps Go's monotonic time.Time to CLOCK_MONOTONIC with a bracket.
// Its uncertainty is the elapsed bracket width (rounded up); the conversion
// assumes the Go monotonic clock and syscall use the same Linux time namespace.
func (r *Recorder) Scheduled(id uint64, intended time.Time) {
	if r == nil {
		return
	}
	before := time.Now()
	ns, err := monotonicNS()
	after := time.Now()
	if err != nil {
		r.add(id, "intended", "", 0, 0, err)
		return
	}
	width := after.Sub(before)
	if width < 0 {
		r.add(id, "intended", "", 0, 0, errors.New("monotonic clock bracket reversed"))
		return
	}
	mid := before.Add(width / 2)
	delta := intended.Sub(mid).Nanoseconds()
	if delta < 0 {
		if delta == math.MinInt64 || uint64(-delta) > ns {
			r.add(id, "intended", "", 0, 0, errors.New("clock conversion underflow"))
			return
		}
		ns -= uint64(-delta)
	} else {
		if uint64(delta) > math.MaxUint64-ns {
			r.add(id, "intended", "", 0, 0, errors.New("clock conversion overflow"))
			return
		}
		ns += uint64(delta)
	}
	r.add(id, "intended", "", ns, uint64(width.Nanoseconds())+1, nil)
}

// Close flushes a complete trailer only when no events were lost. Call after
// all producers have joined. A missing trailer means the trace is incomplete.
func (r *Recorder) Close() error {
	if r == nil {
		return nil
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	enc := json.NewEncoder(r.f)
	for _, e := range r.items {
		if err := enc.Encode(e); err != nil {
			return errors.Join(err, r.f.Close())
		}
	}
	namespace, err := os.Readlink("/proc/self/ns/time")
	if err != nil {
		namespace = "unavailable"
	}
	t := trailer{SchemaVersion: 1, RecordType: "trailer", Role: r.role, PID: r.pid, Clock: "CLOCK_MONOTONIC", TimeNamespace: namespace, EventCount: len(r.items), Overflow: r.overflow, ClockError: r.clockError, Complete: !r.overflow && !r.clockError}
	err = enc.Encode(t)
	if r.overflow || r.clockError {
		err = errors.Join(err, errors.New("event recording lost data"))
	}
	return errors.Join(err, r.f.Close())
}

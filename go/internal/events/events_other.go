//go:build !linux

package events

import (
	"context"
	"errors"
	"time"
)

// Recorder is unavailable off Linux; tracing disabled remains a no-op.
type Recorder struct{}

func Start(dir, role string) (*Recorder, error) {
	if dir != "" {
		return nil, errors.New("event tracing requires Linux CLOCK_MONOTONIC")
	}
	return nil, nil
}

func WithRecorder(ctx context.Context, _ *Recorder) context.Context { return ctx }
func From(context.Context) *Recorder                                { return nil }
func (*Recorder) Mark(uint64, string, string)                       {}
func (*Recorder) Scheduled(uint64, time.Time)                       {}
func (*Recorder) Close() error                                      { return nil }

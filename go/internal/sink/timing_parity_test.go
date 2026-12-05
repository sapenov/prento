package sink

import (
	"context"
	"errors"
	"testing"
	"testing/synctest"
	"time"
)

func TestPauseObservableDuration(t *testing.T) {
	for _, tc := range []struct {
		name         string
		milliseconds float64
		want         time.Duration
	}{
		{"submillisecond", .06, 60 * time.Microsecond},
		{"fractional_millisecond", 2.5, 2500 * time.Microsecond},
		{"zero", 0, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				start := time.Now()
				if err := pause(context.Background(), tc.milliseconds); err != nil {
					t.Fatal(err)
				}
				if got := time.Since(start); got != tc.want {
					t.Fatalf("elapsed %s, want %s", got, tc.want)
				}
			})
		})
	}
}

func TestPauseAlreadyCancelled(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		start := time.Now()
		if err := pause(ctx, 10); !errors.Is(err, context.Canceled) {
			t.Fatalf("got %v, want cancellation", err)
		}
		if elapsed := time.Since(start); elapsed != 0 {
			t.Fatalf("pre-cancelled pause consumed %s", elapsed)
		}
	})
}

func TestPauseInterruptsOnCancellation(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		start := time.Now()
		done := make(chan error, 1)
		go func() { done <- pause(ctx, 10) }()
		synctest.Wait() // Ensure the pause is actually waiting before time advances.
		time.Sleep(2500 * time.Microsecond)
		cancel()
		if err := <-done; !errors.Is(err, context.Canceled) {
			t.Fatalf("got %v, want cancellation", err)
		}
		if elapsed := time.Since(start); elapsed != 2500*time.Microsecond {
			t.Fatalf("interrupted after %s", elapsed)
		}
	})
}

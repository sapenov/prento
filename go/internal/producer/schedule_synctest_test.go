package producer

import (
	"bytes"
	"context"
	"encoding/csv"
	"encoding/json"
	"os"
	"testing"
	"testing/synctest"
	"time"
)

func TestScheduledStartCancellationWithVirtualTime(t *testing.T) {
	cfg := baseConfig(t)
	cfg.StartDelayMS = 5000
	// An invalid endpoint makes an accidental early dial fail before opening a socket.
	cfg.Target = ""

	synctest.Test(t, func(t *testing.T) {
		start := time.Now()
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		var summary bytes.Buffer
		done := make(chan error, 1)
		go func() { done <- Run(ctx, cfg, &summary) }()
		// Ensure the producer reaches its scheduled wait before advancing time.
		synctest.Wait()
		time.Sleep(time.Second)
		cancel()
		synctest.Wait()
		select {
		case err := <-done:
			if err != nil {
				t.Fatal(err)
			}
		default:
			t.Fatal("producer did not exit after cancellation")
		}
		if elapsed := time.Since(start); elapsed != time.Second {
			t.Fatalf("virtual elapsed time = %v, want 1s", elapsed)
		}
		var got map[string]uint64
		if err := json.Unmarshal(summary.Bytes(), &got); err != nil {
			t.Fatal(err)
		}
		for _, key := range []string{"generated", "completed", "failed_unknown", "producer_drop"} {
			if got[key] != 0 {
				t.Fatalf("%s = %d, want 0: %s", key, got[key], summary.String())
			}
		}
		file, err := os.Open(cfg.Output)
		if err != nil {
			t.Fatal(err)
		}
		defer file.Close()
		rows, err := csv.NewReader(file).ReadAll()
		if err != nil || len(rows) != 1 || len(rows[0]) != 10 || rows[0][0] != "id" {
			t.Fatalf("expected only CSV header, got %v, %v", rows, err)
		}
	})
}

package metrics

import (
	"encoding/json"
	"errors"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestCaptureRecordsRuntimeGCWithoutEstimatingHistogramSum(t *testing.T) {
	dir := t.TempDir()
	if err := Capture(dir, "producer", func() error { runtime.GC(); runtime.GC(); return nil }); err != nil {
		t.Fatal(err)
	}
	files, err := filepath.Glob(filepath.Join(dir, "producer-*-gc.json"))
	if err != nil || len(files) != 1 {
		t.Fatalf("files %v: %v", files, err)
	}
	data, err := os.ReadFile(files[0])
	if err != nil {
		t.Fatal(err)
	}
	var raw struct {
		SchemaVersion  int    `json:"schema_version"`
		Role           string `json:"role"`
		PID            int    `json:"pid"`
		RuntimeVersion string `json:"runtime_version"`
		Started        string `json:"started_at_utc"`
		Ended          string `json:"ended_at_utc"`
		Histogram      struct {
			Metric  string   `json:"metric"`
			Buckets []any    `json:"buckets_seconds"`
			Start   []uint64 `json:"counts_start"`
			End     []uint64 `json:"counts_end"`
			Delta   []uint64 `json:"counts_delta"`
		} `json:"gc_pause_histogram"`
		MemStats struct {
			Start uint64 `json:"start"`
			End   uint64 `json:"end"`
			Delta uint64 `json:"delta"`
		} `json:"memstats_pause_total_ns"`
	}
	if err := json.Unmarshal(data, &raw); err != nil {
		t.Fatal(err)
	}
	if raw.SchemaVersion != 1 || raw.Role != "producer" || raw.PID != os.Getpid() || raw.RuntimeVersion != runtime.Version() || raw.Started == "" || raw.Ended == "" {
		t.Fatalf("metadata: %+v", raw)
	}
	h := raw.Histogram
	if h.Metric != "/sched/pauses/total/gc:seconds" || len(h.Buckets) != len(h.Delta)+1 || len(h.Start) != len(h.Delta) || len(h.End) != len(h.Delta) {
		t.Fatalf("invalid histogram dimensions: %+v", h)
	}
	if h.Buckets[0] != "-Inf" || h.Buckets[len(h.Buckets)-1] != "+Inf" {
		t.Fatalf("infinity handling: %v %v", h.Buckets[0], h.Buckets[len(h.Buckets)-1])
	}
	var count uint64
	for i := range h.Delta {
		if h.End[i] < h.Start[i] || h.Delta[i] != h.End[i]-h.Start[i] {
			t.Fatalf("bucket %d mismatch", i)
		}
		count += h.Delta[i]
	}
	if count == 0 {
		t.Fatal("forced GC produced no observed runtime pause events")
	}
	if raw.MemStats.End < raw.MemStats.Start || raw.MemStats.Delta != raw.MemStats.End-raw.MemStats.Start || raw.MemStats.Delta == 0 {
		t.Fatalf("memstats delta: %+v", raw.MemStats)
	}
}

func TestCaptureDisabledAndFailureHandling(t *testing.T) {
	want := errors.New("work failed")
	calls := 0
	if err := Capture("", "producer", func() error { calls++; return want }); !errors.Is(err, want) || calls != 1 {
		t.Fatalf("disabled: %v calls=%d", err, calls)
	}
	dir := t.TempDir()
	if err := Capture(dir, "sink", func() error { return want }); !errors.Is(err, want) {
		t.Fatalf("work error: %v", err)
	}
	if err := Capture(dir, "sink", func() error { t.Error("must not overwrite existing sidecar"); return nil }); err == nil {
		t.Fatal("duplicate output accepted")
	}
	file := filepath.Join(t.TempDir(), "file")
	if err := os.WriteFile(file, []byte("x"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := Capture(file, "collector", func() error { t.Error("must not run when output cannot be created"); return nil }); err == nil {
		t.Fatal("bad directory accepted")
	}
}

func TestHistogramValidationAndInfinityEncoding(t *testing.T) {
	start := histogramSnapshot{buckets: []float64{math.Inf(-1), 0, 1, math.Inf(1)}, counts: []uint64{0, 2, 1}}
	end := histogramSnapshot{buckets: append([]float64(nil), start.buckets...), counts: []uint64{0, 5, 3}}
	h, err := histogramDelta(start, end)
	if err != nil {
		t.Fatal(err)
	}
	if h.CountsDelta[1] != 3 || h.CountsDelta[2] != 2 || h.BucketsSeconds[0] != "-Inf" || h.BucketsSeconds[3] != "+Inf" {
		t.Fatalf("histogram: %+v", h)
	}
	end.counts[1] = 1
	if _, err := histogramDelta(start, end); err == nil {
		t.Fatal("accepted decreasing cumulative counter")
	}
	end.counts[1] = 5
	end.buckets[1] = math.NaN()
	if _, err := histogramDelta(start, end); err == nil {
		t.Fatal("accepted invalid boundary")
	}
	end.buckets = []float64{0, 1}
	if _, err := histogramDelta(start, end); err == nil {
		t.Fatal("accepted mismatched buckets")
	}
}

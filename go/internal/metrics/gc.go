// Package metrics records opt-in per-process Go runtime GC observations.
package metrics

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"runtime"
	runtimemetrics "runtime/metrics"
	"time"
)

const gcPauseMetric = "/sched/pauses/total/gc:seconds"

type histogramSnapshot struct {
	buckets []float64
	counts  []uint64
}

type histogramReport struct {
	Metric         string   `json:"metric"`
	BucketsSeconds []any    `json:"buckets_seconds"`
	CountsStart    []uint64 `json:"counts_start"`
	CountsEnd      []uint64 `json:"counts_end"`
	CountsDelta    []uint64 `json:"counts_delta"`
}

type scalarReport struct {
	Start uint64 `json:"start"`
	End   uint64 `json:"end"`
	Delta uint64 `json:"delta"`
}

type report struct {
	SchemaVersion  int             `json:"schema_version"`
	Role           string          `json:"role"`
	PID            int             `json:"pid"`
	RuntimeVersion string          `json:"runtime_version"`
	StartedAtUTC   string          `json:"started_at_utc"`
	EndedAtUTC     string          `json:"ended_at_utc"`
	Histogram      histogramReport `json:"gc_pause_histogram"`
	MemStats       scalarReport    `json:"memstats_pause_total_ns"`
}

func snapshot() (histogramSnapshot, uint64, error) {
	samples := []runtimemetrics.Sample{{Name: gcPauseMetric}}
	runtimemetrics.Read(samples)
	if samples[0].Value.Kind() != runtimemetrics.KindFloat64Histogram {
		return histogramSnapshot{}, 0, errors.New("runtime GC pause histogram unavailable")
	}
	h := samples[0].Value.Float64Histogram()
	// Runtime metric storage may be reused by a later read.
	copyHist := histogramSnapshot{buckets: append([]float64(nil), h.Buckets...), counts: append([]uint64(nil), h.Counts...)}
	var memory runtime.MemStats
	runtime.ReadMemStats(&memory)
	return copyHist, memory.PauseTotalNs, nil
}

func histogramDelta(start, end histogramSnapshot) (histogramReport, error) {
	if len(start.buckets) != len(start.counts)+1 || len(end.buckets) != len(start.buckets) || len(end.counts) != len(start.counts) {
		return histogramReport{}, errors.New("incompatible GC histogram dimensions")
	}
	h := histogramReport{Metric: gcPauseMetric, BucketsSeconds: make([]any, len(start.buckets)), CountsStart: append([]uint64(nil), start.counts...), CountsEnd: append([]uint64(nil), end.counts...), CountsDelta: make([]uint64, len(start.counts))}
	for i, b := range start.buckets {
		if math.IsNaN(b) || b != end.buckets[i] || (i > 0 && b <= start.buckets[i-1]) {
			return histogramReport{}, errors.New("invalid or changed GC histogram boundaries")
		}
		switch {
		case math.IsInf(b, -1):
			h.BucketsSeconds[i] = "-Inf"
		case math.IsInf(b, 1):
			h.BucketsSeconds[i] = "+Inf"
		default:
			h.BucketsSeconds[i] = b
		}
	}
	for i, value := range end.counts {
		if value < start.counts[i] {
			return histogramReport{}, errors.New("GC histogram counter decreased")
		}
		h.CountsDelta[i] = value - start.counts[i]
	}
	return h, nil
}

// Capture executes run and writes an opt-in versioned sidecar. An empty dir
// executes run without collecting or writing metrics. Sampling the runtime
// histogram and MemStats is sequential, so their boundaries are not atomic.
// A crash or uncatchable termination may leave an incomplete sidecar.
func Capture(dir, role string, run func() error) error {
	if dir == "" {
		return run()
	}
	if role != "producer" && role != "collector" && role != "sink" {
		role = "prento"
	}
	if err := os.MkdirAll(dir, 0755); err != nil {
		return err
	}
	path := filepath.Join(dir, fmt.Sprintf("%s-%d-gc.json", role, os.Getpid()))
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0644)
	if err != nil {
		return err
	}
	started := time.Now().UTC().Format(time.RFC3339Nano)
	start, startNS, err := snapshot()
	if err != nil {
		return errors.Join(err, f.Close())
	}
	runErr := run()
	end, endNS, sampleErr := snapshot()
	ended := time.Now().UTC().Format(time.RFC3339Nano)
	if sampleErr != nil {
		return errors.Join(runErr, sampleErr, f.Close())
	}
	hist, err := histogramDelta(start, end)
	if err != nil {
		return errors.Join(runErr, err, f.Close())
	}
	if endNS < startNS {
		return errors.Join(runErr, errors.New("MemStats pause total decreased"), f.Close())
	}
	out := report{SchemaVersion: 1, Role: role, PID: os.Getpid(), RuntimeVersion: runtime.Version(), StartedAtUTC: started, EndedAtUTC: ended, Histogram: hist, MemStats: scalarReport{Start: startNS, End: endNS, Delta: endNS - startNS}}
	enc := json.NewEncoder(f)
	err = enc.Encode(out)
	return errors.Join(runErr, err, f.Close())
}

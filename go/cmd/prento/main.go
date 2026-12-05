package main

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/sapenov/prento/go/internal/collector"
	"github.com/sapenov/prento/go/internal/config"
	"github.com/sapenov/prento/go/internal/events"
	"github.com/sapenov/prento/go/internal/metrics"
	"github.com/sapenov/prento/go/internal/producer"
	"github.com/sapenov/prento/go/internal/sink"
)

type options struct {
	args config.Args
	err  error
}

func (o *options) number(key string, fallback, max uint64) uint64 {
	v, err := o.args.Uint(key, fallback)
	if err == nil && v > max {
		err = fmt.Errorf("--%s out of range", key)
	}
	if err != nil && o.err == nil {
		o.err = err
	}
	return v
}

func (o *options) real(key string, fallback float64) float64 {
	v, err := o.args.Float(key, fallback)
	if err != nil && o.err == nil {
		o.err = err
	}
	return v
}

func collectorConfig(a config.Args) (collector.Config, error) {
	o := options{args: a}
	c := collector.Config{
		Bind: a.String("bind", "127.0.0.1"), Port: int(o.number("port", 9000, 65535)),
		MetricsPort: int(o.number("metrics-port", 9090, 65535)), Sink: a.String("sink", "127.0.0.1:9001"),
		Admission: a.String("admission", "push"), Policy: a.String("policy", "fifo"),
		BufferBytes: o.number("buffer-bytes", 1048576, 1073741824), MaxBatchBytes: o.number("max-batch-bytes", 65536, 1073741824),
		Timeout:    time.Duration(o.number("timeout-ms", 5000, 60000)) * time.Millisecond,
		MaxClients: int(o.number("max-clients", 128, 1024)), PriorityQuota: uint(o.number("priority-quota", 4, 1000)),
	}
	return c, o.err
}

func sinkConfig(a config.Args) (sink.Config, error) {
	o := options{args: a}
	c := sink.Config{
		Bind: a.String("bind", "127.0.0.1"), Port: int(o.number("port", 9001, 65535)),
		BytesPerSec: o.real("bytes-per-sec", 1048576), MaxBatchBytes: o.number("max-batch-bytes", 16777216, 1073741824),
		SlowFactor: o.real("slow-factor", 10), SlowStartMS: o.real("slow-start-ms", 1000), SlowMS: o.real("slow-ms", 0),
		OutageStartMS: o.real("outage-start-ms", 1000), OutageMS: o.real("outage-ms", 0),
	}
	return c, o.err
}

func producerConfig(a config.Args) (producer.Config, error) {
	o := options{args: a}
	c := producer.Config{
		Target: a.String("target", "127.0.0.1:9000"), Admission: a.String("admission", "push"), Output: a.String("output", "outcomes.csv"),
		DurationMS: int(o.number("duration-ms", 3000, 3600000)), Producers: int(o.number("producers", 16, 256)),
		QueueItems: int(o.number("queue-items", 128, 100000)), TimeoutMS: int(o.number("timeout-ms", 5000, 60000)),
		CriticalBytes: int(o.number("critical-bytes", 256, 16777216)), BulkBytes: int(o.number("bulk-bytes", 32768, 16777216)),
		StartDelayMS: int(o.number("start-delay-ms", 100, 60000)), Rate: o.real("rate", 200),
		CriticalFraction: o.real("critical-fraction", .05), BurstFactor: o.real("burst-factor", 1), Seed: o.number("seed", 42, ^uint64(0)),
	}
	return c, o.err
}

func run(ctx context.Context, argv []string) error {
	if len(argv) > 0 && argv[0] == "--help" {
		fmt.Println("prento collector|producer|sink [--option value ...]")
		return nil
	}
	a, err := config.Parse(argv)
	if err != nil {
		return err
	}
	switch a.Command {
	case "collector":
		cfg, err := collectorConfig(a)
		if err != nil {
			return err
		}
		return collector.Run(ctx, cfg)
	case "sink":
		cfg, err := sinkConfig(a)
		if err != nil {
			return err
		}
		return sink.Run(ctx, cfg)
	case "producer":
		cfg, err := producerConfig(a)
		if err != nil {
			return err
		}
		return producer.Run(ctx, cfg, os.Stdout)
	default:
		return fmt.Errorf("unknown command")
	}
}

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	args := os.Args[1:]
	label := "prento"
	if len(args) > 0 {
		label = args[0]
	}
	execute := func() error {
		var recorder *events.Recorder
		if label == "producer" || label == "collector" || label == "sink" {
			var err error
			recorder, err = events.Start(os.Getenv("PRENTO_EVENTS_DIR"), label)
			if err != nil {
				return err
			}
		}
		workErr := metrics.Capture(os.Getenv("PRENTO_METRICS_DIR"), label, func() error { return run(events.WithRecorder(ctx, recorder), args) })
		return errors.Join(workErr, recorder.Close())
	}
	var err error
	if dir := os.Getenv("PRENTO_PROFILE_DIR"); dir != "" {
		err = captureProfiles(dir, label, execute)
	} else {
		err = execute()
	}
	if err != nil {
		slog.New(slog.NewTextHandler(os.Stderr, nil)).Error("prento failed", "error", err)
		os.Exit(1)
	}
}

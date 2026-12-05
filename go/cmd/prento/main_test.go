package main

import (
	"testing"
	"time"

	"github.com/sapenov/prento/go/internal/config"
)

func TestCollectorDefaults(t *testing.T) {
	a, _ := config.Parse([]string{"collector"})
	c, err := collectorConfig(a)
	if err != nil || c.Bind != "127.0.0.1" || c.Port != 9000 || c.MetricsPort != 9090 || c.Sink != "127.0.0.1:9001" || c.Admission != "push" || c.Policy != "fifo" || c.BufferBytes != 1048576 || c.MaxBatchBytes != 65536 || c.Timeout != 5*time.Second || c.MaxClients != 128 || c.PriorityQuota != 4 {
		t.Fatalf("collector defaults: %+v, %v", c, err)
	}
}

func TestSinkDefaults(t *testing.T) {
	a, _ := config.Parse([]string{"sink"})
	c, err := sinkConfig(a)
	if err != nil || c.Bind != "127.0.0.1" || c.Port != 9001 || c.BytesPerSec != 1048576 || c.MaxBatchBytes != 16777216 || c.SlowFactor != 10 || c.SlowStartMS != 1000 || c.SlowMS != 0 || c.OutageStartMS != 1000 || c.OutageMS != 0 {
		t.Fatalf("sink defaults: %+v, %v", c, err)
	}
}

func TestConfigurationRejectsOverflowAndBadValues(t *testing.T) {
	for _, args := range [][]string{{"collector", "--port", "18446744073709551615"}, {"collector", "--timeout-ms", "bogus"}, {"sink", "--bytes-per-sec", "NaN"}} {
		a, err := config.Parse(args)
		if err != nil {
			t.Fatal(err)
		}
		if a.Command == "collector" {
			_, err = collectorConfig(a)
		} else {
			_, err = sinkConfig(a)
		}
		if err == nil {
			t.Fatalf("accepted %q", args)
		}
	}
}

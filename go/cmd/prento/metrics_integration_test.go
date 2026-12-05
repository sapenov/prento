//go:build linux

package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"
)

func TestMetricsProcessHelper(t *testing.T) {
	role := os.Getenv("PRENTO_TEST_ROLE")
	if role == "" {
		return
	}
	if role == "sink" {
		os.Args = []string{"prento", "sink", "--port", os.Getenv("PRENTO_TEST_PORT")}
	} else {
		os.Args = []string{"prento", "producer", "--duration-ms", "1", "--rate", "1", "--producers", "1", "--start-delay-ms", "0", "--timeout-ms", "100", "--target", "127.0.0.1:1", "--output", os.Getenv("PRENTO_TEST_OUT")}
	}
	main()
}

func assertSidecar(t *testing.T, dir, role string, pid int) {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(dir, fmt.Sprintf("%s-%d-gc.json", role, pid)))
	if err != nil {
		t.Fatal(err)
	}
	var doc struct {
		Schema int    `json:"schema_version"`
		Role   string `json:"role"`
		PID    int    `json:"pid"`
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		t.Fatal(err)
	}
	if doc.Schema != 1 || doc.Role != role || doc.PID != pid {
		t.Fatalf("bad sidecar metadata: %+v", doc)
	}
}

func TestMetricsProducerSummaryAndNormalExit(t *testing.T) {
	dir := t.TempDir()
	cmd := exec.Command(os.Args[0], "-test.run=^TestMetricsProcessHelper$")
	cmd.Env = append(os.Environ(), "PRENTO_TEST_ROLE=producer", "PRENTO_METRICS_DIR="+dir, "PRENTO_TEST_OUT="+filepath.Join(dir, "out.csv"))
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	if err := cmd.Run(); err != nil {
		t.Fatalf("producer: %v: %s", err, out.String())
	}
	var summary map[string]any
	if err := json.Unmarshal([]byte(strings.SplitN(out.String(), "\n", 2)[0]), &summary); err != nil {
		t.Fatalf("summary: %v: %s", err, out.String())
	}
	if summary["generated"] != float64(1) {
		t.Fatalf("unexpected summary: %v", summary)
	}
	assertSidecar(t, dir, "producer", cmd.Process.Pid)
}

func TestMetricsSinkGracefulSignal(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	port := l.Addr().(*net.TCPAddr).Port
	l.Close()
	dir := t.TempDir()
	cmd := exec.Command(os.Args[0], "-test.run=^TestMetricsProcessHelper$")
	cmd.Env = append(os.Environ(), "PRENTO_TEST_ROLE=sink", "PRENTO_TEST_PORT="+fmt.Sprint(port), "PRENTO_METRICS_DIR="+dir)
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer cmd.Process.Kill()
	addr := fmt.Sprintf("127.0.0.1:%d", port)
	deadline := time.Now().Add(3 * time.Second)
	for {
		c, e := net.DialTimeout("tcp4", addr, 50*time.Millisecond)
		if e == nil {
			c.Close()
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("sink failed to become ready")
		}
		time.Sleep(10 * time.Millisecond)
	}
	if err := cmd.Process.Signal(syscall.SIGTERM); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("sink: %v: %s", err, out.String())
		}
	case <-time.After(3 * time.Second):
		t.Fatal("sink did not stop")
	}
	assertSidecar(t, dir, "sink", cmd.Process.Pid)
}

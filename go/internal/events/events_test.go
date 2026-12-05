//go:build linux

package events

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

func readRecords(t *testing.T, dir string) []map[string]any {
	t.Helper()
	paths, err := filepath.Glob(filepath.Join(dir, "producer-*-events.jsonl"))
	if err != nil || len(paths) != 1 {
		t.Fatalf("paths: %v %v", paths, err)
	}
	f, err := os.Open(paths[0])
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	var rows []map[string]any
	s := bufio.NewScanner(f)
	for s.Scan() {
		var row map[string]any
		if err := json.Unmarshal(s.Bytes(), &row); err != nil {
			t.Fatal(err)
		}
		rows = append(rows, row)
	}
	if err := s.Err(); err != nil {
		t.Fatal(err)
	}
	return rows
}

func TestEventsWriteActualStagesAndTrailer(t *testing.T) {
	dir := t.TempDir()
	r, err := newRecorder(dir, "producer", 8)
	if err != nil {
		t.Fatal(err)
	}
	r.Mark(1, "created", "")
	r.Scheduled(1, time.Now().Add(time.Second))
	r.Mark(1, "terminal", "completed")
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
	rows := readRecords(t, dir)
	if len(rows) != 4 {
		t.Fatalf("records = %d", len(rows))
	}
	for i, stage := range []string{"created", "intended", "terminal"} {
		if rows[i]["record_type"] != "event" || rows[i]["stage"] != stage || rows[i]["role"] != "producer" || rows[i]["id"] != float64(1) || rows[i]["monotonic_ns"].(float64) <= 0 {
			t.Fatalf("record %d: %v", i, rows[i])
		}
	}
	if rows[2]["outcome"] != "completed" {
		t.Fatal(rows[2])
	}
	if rows[3]["record_type"] != "trailer" || rows[3]["complete"] != true || rows[3]["event_count"] != float64(3) || rows[3]["clock"] != "CLOCK_MONOTONIC" {
		t.Fatal(rows[3])
	}
}

func TestEventsOverflowAndNoOverwrite(t *testing.T) {
	dir := t.TempDir()
	r, err := newRecorder(dir, "producer", 1)
	if err != nil {
		t.Fatal(err)
	}
	r.Mark(1, "created", "")
	r.Mark(1, "enqueued", "")
	if err := r.Close(); err == nil {
		t.Fatal("overflow must fail")
	}
	rows := readRecords(t, dir)
	if len(rows) != 2 || rows[1]["overflow"] != true || rows[1]["complete"] != false {
		t.Fatal(rows)
	}
	if _, err := newRecorder(dir, "producer", 1); err == nil {
		t.Fatal("overwrote existing file")
	}
}

func TestClockMatchesCPP(t *testing.T) {
	helper := os.Getenv("PRENTO_CPP_CLOCK_FIXTURE")
	if helper == "" {
		t.Skip("set PRENTO_CPP_CLOCK_FIXTURE")
	}
	before, err := monotonicNS()
	if err != nil {
		t.Fatal(err)
	}
	out, err := exec.Command(helper).Output()
	if err != nil {
		t.Fatal(err)
	}
	after, err := monotonicNS()
	if err != nil {
		t.Fatal(err)
	}
	cpp, err := strconv.ParseUint(strings.TrimSpace(string(out)), 10, 64)
	if err != nil {
		t.Fatal(err)
	}
	if cpp < before || cpp > after {
		t.Fatal(fmt.Sprintf("C++ monotonic %d outside Go bracket %d..%d", cpp, before, after))
	}
}

func TestScheduledConversionIsWithinClockBracket(t *testing.T) {
	dir := t.TempDir()
	r, err := newRecorder(dir, "producer", 2)
	if err != nil {
		t.Fatal(err)
	}
	before, err := monotonicNS()
	if err != nil {
		t.Fatal(err)
	}
	const ahead = time.Second
	intended := time.Now().Add(ahead)
	r.Scheduled(1, intended)
	after, err := monotonicNS()
	if err != nil {
		t.Fatal(err)
	}
	got := r.items[0]
	if got.MonotonicNS < before+uint64(ahead) || got.MonotonicNS > after+uint64(ahead) {
		t.Fatalf("scheduled %d outside %d..%d", got.MonotonicNS, before+uint64(ahead), after+uint64(ahead))
	}
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
}

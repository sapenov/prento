package main

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestProfilesCreateCPUAndHeapFiles(t *testing.T) {
	dir := t.TempDir()
	if err := captureProfiles(dir, "producer", func() error { return nil }); err != nil {
		t.Fatal(err)
	}
	for _, suffix := range []string{"cpu", "heap"} {
		files, err := filepath.Glob(filepath.Join(dir, "producer-*-"+suffix+".pprof"))
		if err != nil || len(files) != 1 {
			t.Fatalf("%s files: %v, %v", suffix, files, err)
		}
		info, err := os.Stat(files[0])
		if err != nil || info.Size() == 0 {
			t.Fatalf("empty profile: %v, %v", info, err)
		}
	}
}

func TestProfilesPropagateRunFailure(t *testing.T) {
	want := errors.New("run failed")
	if err := captureProfiles(t.TempDir(), "sink", func() error { return want }); !errors.Is(err, want) {
		t.Fatalf("error: %v", err)
	}
}

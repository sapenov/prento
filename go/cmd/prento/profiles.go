package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"runtime/pprof"
)

// captureProfiles is opt-in; profiled runs must not be mixed with benchmark trials.
func captureProfiles(dir, label string, run func() error) error {
	if err := os.MkdirAll(dir, 0755); err != nil {
		return err
	}
	if label != "producer" && label != "collector" && label != "sink" {
		label = "prento"
	}
	base := fmt.Sprintf("%s-%d", label, os.Getpid())
	cpu, err := os.Create(filepath.Join(dir, base+"-cpu.pprof"))
	if err != nil {
		return err
	}
	if err := pprof.StartCPUProfile(cpu); err != nil {
		_ = cpu.Close()
		return err
	}
	var runErr error
	func() {
		defer pprof.StopCPUProfile()
		runErr = run()
	}()
	if err := cpu.Close(); err != nil {
		runErr = errors.Join(runErr, err)
	}
	heap, err := os.Create(filepath.Join(dir, base+"-heap.pprof"))
	if err != nil {
		return errors.Join(runErr, err)
	}
	runtime.GC()
	err = pprof.WriteHeapProfile(heap)
	return errors.Join(runErr, err, heap.Close())
}

package scenario

import (
	"bufio"
	"bytes"
	"fmt"
	"math"
	"os"
	"os/exec"
	"strconv"
	"testing"
)

// These first-five values were emitted by tests/fixtures/mt_fixture.cpp,
// using the C++ standard library's std::mt19937_64.
func TestKnownCPPVectors(t *testing.T) {
	cases := []struct {
		seed uint64
		want []uint64
	}{
		{0, []uint64{2947667278772165694, 18301848765998365067, 729919693006235833, 11021831128136023278, 10003392056472839596}},
		{7, []uint64{13915952638675311015, 17511516338625233250, 2165911192842364878, 16452894106784333046, 2606000371313139421}},
		{42, []uint64{13930160852258120406, 11788048577503494824, 13874630024467741450, 2513787319205155662, 16662371453428439381}},
		{2026, []uint64{5856769961467801901, 12070761076249971720, 8939233974677842641, 14004732731551696106, 4715166418815995474}},
		{math.MaxUint64, []uint64{478026398904862820, 13243134898385798468, 709236020254955927, 9482188692832154854, 17279096482229114326}},
	}
	for _, tc := range cases {
		t.Run(fmt.Sprint(tc.seed), func(t *testing.T) {
			generator := New(tc.seed)
			for i, want := range tc.want {
				if got := generator.Uint64(); got != want {
					t.Fatalf("output %d = %d, want %d", i, got, want)
				}
			}
		})
	}
}

func TestCPPSequenceAcrossTwists(t *testing.T) {
	helper := os.Getenv("PRENTO_CPP_MT_FIXTURE")
	if helper == "" {
		t.Skip("set PRENTO_CPP_MT_FIXTURE to the compiled C++ fixture")
	}
	const count = 625 // crosses two 312-word twist boundaries
	for _, seed := range []uint64{0, 7, 42, 2026, math.MaxUint64} {
		t.Run(fmt.Sprint(seed), func(t *testing.T) {
			out, err := exec.Command(helper, strconv.FormatUint(seed, 10), strconv.Itoa(count)).Output()
			if err != nil {
				t.Fatal(err)
			}
			scanner := bufio.NewScanner(bytes.NewReader(out))
			generator := New(seed)
			for i := 0; i < count; i++ {
				if !scanner.Scan() {
					t.Fatalf("C++ output ended at %d: %v", i, scanner.Err())
				}
				want, err := strconv.ParseUint(scanner.Text(), 10, 64)
				if err != nil {
					t.Fatal(err)
				}
				if got := generator.Uint64(); got != want {
					t.Fatalf("seed %d output %d = %d, want %d", seed, i, got, want)
				}
			}
			if scanner.Scan() {
				t.Fatal("unexpected extra reference value")
			}
			if err := scanner.Err(); err != nil {
				t.Fatal(err)
			}
		})
	}
}

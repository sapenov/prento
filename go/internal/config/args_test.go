package config

import (
	"math"
	"strings"
	"testing"
)

func TestParseCommandOptions(t *testing.T) {
	a, err := Parse([]string{"collector", "--port", "9000", "--policy", "priority"})
	if err != nil || a.Command != "collector" || a.String("policy", "fifo") != "priority" {
		t.Fatalf("parse: %+v, %v", a, err)
	}
	port, err := a.Uint("port", 1)
	if err != nil || port != 9000 {
		t.Fatalf("port: %d, %v", port, err)
	}
	if a.String("bind", "127.0.0.1") != "127.0.0.1" {
		t.Fatal("fallback lost")
	}
}

func TestLongSubnormalLiteralIsBounded(t *testing.T) {
	value := "0x1." + strings.Repeat("0", 4096) + "p-1074"
	a, err := Parse([]string{"sink", "--slow-ms", value})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := a.Float("slow-ms", 0); err == nil {
		t.Fatal("unbounded subnormal literal accepted")
	}
}

func TestRejectInvalidArguments(t *testing.T) {
	for _, args := range [][]string{
		{}, {"unknown"}, {"producer", "--port", "1"}, {"sink", "--port"},
		{"sink", "port", "1"}, {"sink", "--port", "1", "--port", "2"},
	} {
		if _, err := Parse(args); err == nil {
			t.Fatalf("accepted %q", args)
		}
	}
}

func TestRejectInvalidNumericValues(t *testing.T) {
	for _, v := range []string{"-1", "12x", ""} {
		a, err := Parse([]string{"sink", "--port", v})
		if err != nil {
			t.Fatal(err)
		}
		if _, err := a.Uint("port", 0); err == nil {
			t.Fatalf("accepted %q", v)
		}
	}
	for _, v := range []string{"NaN", "+Inf", "1x", "", "1_0"} {
		a, err := Parse([]string{"sink", "--bytes-per-sec", v})
		if err != nil {
			t.Fatal(err)
		}
		if _, err := a.Float("bytes-per-sec", 1); err == nil {
			t.Fatalf("accepted %q", v)
		}
	}
}

func TestCppHexadecimalFloatWithoutExponent(t *testing.T) {
	a, err := Parse([]string{"sink", "--bytes-per-sec", "0x1"})
	if err != nil {
		t.Fatal(err)
	}
	f, err := a.Float("bytes-per-sec", 0)
	if err != nil || f != 1 {
		t.Fatalf("rate: %g, %v", f, err)
	}
}

func TestCppNumericLeadingSpaceAndPlus(t *testing.T) {
	a, err := Parse([]string{"sink", "--port", "  +42", "--bytes-per-sec", "  1.5"})
	if err != nil {
		t.Fatal(err)
	}
	n, err := a.Uint("port", 0)
	if err != nil || n != 42 {
		t.Fatalf("port: %d, %v", n, err)
	}
	f, err := a.Float("bytes-per-sec", 0)
	if err != nil || f != 1.5 {
		t.Fatalf("rate: %g, %v", f, err)
	}
}

func TestCppFloatUnderflow(t *testing.T) {
	for _, tc := range []struct {
		input   string
		want    float64
		invalid bool
	}{
		{"1e-320", 0, true}, {"-1e-320", 0, true}, {"1e-400", 0, true},
		{"0x1.8p-1074", 0, true}, {"-0x1p-1075", 0, true},
		{"0e-400", 0, false}, {"0e-999999999", 0, false},
		{"-0e-400", math.Copysign(0, -1), false},
		{"0x1p-1074", math.SmallestNonzeroFloat64, false},
		{"0x2p-1074", 2 * math.SmallestNonzeroFloat64, false},
		{"0x0.fffffffffffffp-1022", math.Float64frombits(0x000fffffffffffff), false},
		{"0x1p-1022", math.Float64frombits(0x0010000000000000), false},
	} {
		t.Run(tc.input, func(t *testing.T) {
			a, err := Parse([]string{"sink", "--slow-ms", tc.input})
			if err != nil {
				t.Fatal(err)
			}
			got, err := a.Float("slow-ms", 0)
			if tc.invalid {
				if err == nil {
					t.Fatalf("accepted underflow %q as %g", tc.input, got)
				}
			} else if err != nil || math.Float64bits(got) != math.Float64bits(tc.want) {
				t.Fatalf("got %g, %v; want %g", got, err, tc.want)
			}
		})
	}
}

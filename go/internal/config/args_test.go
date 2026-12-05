package config

import "testing"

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

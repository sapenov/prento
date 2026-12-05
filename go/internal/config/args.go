// Package config parses the C++ executable's command-specific option syntax.
package config

import (
	"fmt"
	"math"
	"math/big"
	"strconv"
	"strings"
)

type Args struct {
	Command string
	values  map[string]string
}

// Parse accepts a command followed by distinct --name value pairs.
func Parse(argv []string) (Args, error) {
	allowed := map[string][]string{
		"collector": {"bind", "port", "metrics-port", "sink", "admission", "policy", "buffer-bytes", "max-batch-bytes", "timeout-ms", "max-clients", "priority-quota"},
		"producer":  {"target", "admission", "duration-ms", "rate", "producers", "critical-fraction", "critical-bytes", "bulk-bytes", "queue-items", "timeout-ms", "seed", "output", "burst-factor", "start-delay-ms"},
		"sink":      {"bind", "port", "bytes-per-sec", "max-batch-bytes", "slow-factor", "slow-start-ms", "slow-ms", "outage-start-ms", "outage-ms"},
	}
	if len(argv) == 0 {
		return Args{}, fmt.Errorf("missing command")
	}
	names, ok := allowed[argv[0]]
	if !ok {
		return Args{}, fmt.Errorf("unknown command %q", argv[0])
	}
	if (len(argv)-1)%2 != 0 {
		return Args{}, fmt.Errorf("options need --name value pairs")
	}
	a := Args{Command: argv[0], values: make(map[string]string)}
	for i := 1; i < len(argv); i += 2 {
		key := argv[i]
		if len(key) < 3 || key[:2] != "--" {
			return Args{}, fmt.Errorf("invalid option %q", key)
		}
		key = key[2:]
		if _, exists := a.values[key]; exists {
			return Args{}, fmt.Errorf("duplicate option %q", key)
		}
		found := false
		for _, name := range names {
			if key == name {
				found = true
				break
			}
		}
		if !found {
			return Args{}, fmt.Errorf("unknown option %q", key)
		}
		a.values[key] = argv[i+1]
	}
	return a, nil
}

func (a Args) String(key, fallback string) string {
	if value, ok := a.values[key]; ok {
		return value
	}
	return fallback
}

func (a Args) Uint(key string, fallback uint64) (uint64, error) {
	value, ok := a.values[key]
	if !ok {
		return fallback, nil
	}
	if value == "" || value[0] == '-' {
		return 0, fmt.Errorf("invalid --%s", key)
	}
	value = strings.TrimLeft(value, " \t\n\r\v\f")
	negative := strings.HasPrefix(value, "-")
	if negative || strings.HasPrefix(value, "+") {
		value = value[1:]
	}
	result, err := strconv.ParseUint(value, 10, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid --%s: %w", key, err)
	}
	if negative {
		result = -result
	}
	return result, nil
}

func (a Args) Float(key string, fallback float64) (float64, error) {
	value, ok := a.values[key]
	if !ok {
		return fallback, nil
	}
	value = strings.TrimLeft(value, " \t\n\r\v\f")
	if strings.Contains(value, "_") {
		return 0, fmt.Errorf("invalid --%s", key)
	}
	hex := strings.TrimPrefix(strings.TrimPrefix(value, "+"), "-")
	if (strings.HasPrefix(hex, "0x") || strings.HasPrefix(hex, "0X")) && !strings.ContainsAny(hex, "pP") {
		value += "p0"
	}
	result, err := strconv.ParseFloat(value, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid --%s: %w", key, err)
	}
	if math.IsInf(result, 0) || math.IsNaN(result) {
		return 0, fmt.Errorf("invalid --%s", key)
	}
	// On the Linux C++ reference, std::stod raises out_of_range for
	// inexact subnormal conversions and nonzero values rounded to zero,
	// while exact subnormals and signed zero remain valid. Avoid building
	// a huge rational for a zero result with an arbitrarily large exponent.
	if result == 0 {
		mantissa := strings.TrimLeft(value, "+-")
		exponents := "eE"
		if strings.HasPrefix(mantissa, "0x") || strings.HasPrefix(mantissa, "0X") {
			mantissa = mantissa[2:]
			exponents = "pP"
		}
		if i := strings.IndexAny(mantissa, exponents); i >= 0 {
			mantissa = mantissa[:i]
		}
		if strings.Trim(mantissa, "0.") != "" {
			return 0, fmt.Errorf("invalid --%s: floating-point underflow", key)
		}
	} else if math.Abs(result) < math.Float64frombits(0x0010000000000000) {
		// Bound arbitrary-precision work on untrusted command-line input.
		// Exceptionally long exact subnormal literals are rejected as a
		// deliberate limit rather than risking unbounded integer allocation.
		const maxSubnormalLiteral = 4096
		if len(value) > maxSubnormalLiteral {
			return 0, fmt.Errorf("invalid --%s: subnormal literal too long", key)
		}
		exact, ok := new(big.Rat).SetString(value)
		if !ok || exact.Cmp(new(big.Rat).SetFloat64(result)) != 0 {
			return 0, fmt.Errorf("invalid --%s: floating-point underflow", key)
		}
	}
	return result, nil
}

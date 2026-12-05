package wire

import (
	"bytes"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"os/exec"
	"runtime"
	"strconv"
	"strings"
	"testing"
)

var example = Header{Type: Announce, Critical: true, Credit: true, ID: 0x0123456789abcdef, Bytes: 0x12345678, Hash: 0x90abcdef, IntendedNS: 0xfedcba9876543210}

func TestGoldenHeader(t *testing.T) {
	want, err := hex.DecodeString("46414e31010101010123456789abcdef1234567890abcdeffedcba9876543210")
	if err != nil {
		t.Fatal(err)
	}
	got := Encode(example)
	if !bytes.Equal(got[:], want) {
		t.Fatalf("encoded %x, want %x", got, want)
	}
	h, err := Decode(want)
	if err != nil || h != example {
		t.Fatalf("decoded %+v, %v; want %+v", h, err, example)
	}
}

func TestRejectMalformedHeader(t *testing.T) {
	valid := Encode(example)
	for _, tc := range []struct {
		name   string
		offset int
		value  byte
	}{
		{"magic", 0, 0}, {"version", 4, 2}, {"type low", 5, 0}, {"type high", 5, 5}, {"critical", 6, 2}, {"credit", 7, 2},
	} {
		t.Run(tc.name, func(t *testing.T) {
			bad := valid
			bad[tc.offset] = tc.value
			if _, err := Decode(bad[:]); err == nil {
				t.Fatal("accepted malformed header")
			}
		})
	}
	for n := 0; n < len(valid); n++ {
		if _, err := Decode(valid[:n]); err == nil {
			t.Fatalf("accepted %d-byte header", n)
		}
	}
	if _, err := Decode(append(valid[:], 0)); err == nil {
		t.Fatal("accepted oversized header")
	}
}

func TestReadWriteHeader(t *testing.T) {
	var buf bytes.Buffer
	if err := WriteHeader(&buf, example); err != nil {
		t.Fatal(err)
	}
	got, err := ReadHeader(&buf)
	if err != nil || got != example {
		t.Fatalf("got %+v, %v", got, err)
	}
	if _, err := ReadHeader(bytes.NewReader([]byte{1, 2})); !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatalf("short read: %v", err)
	}
	if err := WriteHeader(shortWriter{}, example); !errors.Is(err, io.ErrShortWrite) {
		t.Fatalf("short write: %v", err)
	}
}

type shortWriter struct{}

func (shortWriter) Write(p []byte) (int, error) { return len(p) - 1, nil }

func TestChecksum(t *testing.T) {
	if got := Checksum([]byte("abc")); got != 440920331 {
		t.Fatalf("abc: %d", got)
	}
	if got := Checksum(nil); got != 2166136261 {
		t.Fatalf("empty: %d", got)
	}
}

func TestCPPInterop(t *testing.T) {
	helper := os.Getenv("PRENTO_CPP_WIRE_FIXTURE")
	if helper == "" {
		t.Skip("set PRENTO_CPP_WIRE_FIXTURE to the compiled C++ fixture helper")
	}
	cases := []Header{
		example,
		{Type: Grant, ID: 1, Bytes: 1, Hash: 1, IntendedNS: 1},
		{Type: Ack, Critical: true, ID: ^uint64(0), Bytes: ^uint32(0), Hash: ^uint32(0), IntendedNS: ^uint64(0)},
		{Type: Reject, Credit: true, ID: 0x8000000000000000, Bytes: 0x80000000, Hash: 0x80000000, IntendedNS: 0x8000000000000000},
	}
	for i, want := range cases {
		t.Run(strconv.Itoa(i), func(t *testing.T) {
			index := strconv.Itoa(i)
			cpp, err := exec.Command(helper, "encode", index).Output()
			if err != nil {
				t.Fatal(err)
			}
			h, err := Decode(cpp)
			if err != nil || h != want {
				t.Fatalf("C++ encoded %+v, %v; want %+v", h, err, want)
			}
			goBytes := Encode(want)
			cmd := exec.Command(helper, "decode", index)
			cmd.Stdin = bytes.NewReader(goBytes[:])
			if out, err := cmd.CombinedOutput(); err != nil {
				t.Fatalf("C++ rejected Go encoding: %v: %s", err, out)
			}
		})
	}
	allBytes := make([]byte, 256)
	for i := range allBytes {
		allBytes[i] = byte(i)
	}
	long := make([]byte, 65537)
	for i := range long {
		long[i] = byte((i*73 + 19) % 256)
	}
	for name, payload := range map[string][]byte{"empty": nil, "binary": allBytes, "long": long} {
		t.Run("checksum_"+name, func(t *testing.T) {
			cmd := exec.Command(helper, "checksum")
			cmd.Stdin = bytes.NewReader(payload)
			out, err := cmd.Output()
			if err != nil {
				t.Fatal(err)
			}
			cpp, err := strconv.ParseUint(strings.TrimSpace(string(out)), 10, 32)
			if err != nil {
				t.Fatal(err)
			}
			if got := Checksum(payload); got != uint32(cpp) {
				t.Fatalf("Go checksum %d, C++ %d", got, cpp)
			}
		})
	}
}

func FuzzDecode(f *testing.F) {
	seed := Encode(example)
	f.Add(seed[:])
	f.Add([]byte{})
	f.Add([]byte("FAN1"))
	f.Fuzz(func(t *testing.T, data []byte) {
		h, err := Decode(data)
		if err == nil {
			encoded := Encode(h)
			if !bytes.Equal(encoded[:], data) {
				t.Fatalf("noncanonical round trip: %x != %x", encoded, data)
			}
		}
	})
}

func BenchmarkEncode(b *testing.B) {
	var result [HeaderSize]byte
	for b.Loop() {
		result = Encode(example)
	}
	runtime.KeepAlive(result)
}

func BenchmarkDecode(b *testing.B) {
	encoded := Encode(example)
	var result Header
	var err error
	for b.Loop() {
		result, err = Decode(encoded[:])
	}
	runtime.KeepAlive(result)
	runtime.KeepAlive(err)
}

// Package wire implements Prento's fixed-size network-order header.
package wire

import (
	"encoding/binary"
	"errors"
	"io"
)

const HeaderSize = 32

const (
	Announce uint8 = 1
	Grant    uint8 = 2
	Ack      uint8 = 3
	Reject   uint8 = 4
)

// Header describes a message; length and checksum semantics belong to callers.
type Header struct {
	Type       uint8
	Critical   bool
	Credit     bool
	ID         uint64
	Bytes      uint32
	Hash       uint32
	IntendedNS uint64
}

// Encode reproduces the C++ encoder, including for an invalid Type.
func Encode(h Header) [HeaderSize]byte {
	var b [HeaderSize]byte
	binary.BigEndian.PutUint32(b[0:4], 0x46414e31)
	b[4], b[5] = 1, h.Type
	if h.Critical {
		b[6] = 1
	}
	if h.Credit {
		b[7] = 1
	}
	binary.BigEndian.PutUint64(b[8:16], h.ID)
	binary.BigEndian.PutUint32(b[16:20], h.Bytes)
	binary.BigEndian.PutUint32(b[20:24], h.Hash)
	binary.BigEndian.PutUint64(b[24:32], h.IntendedNS)
	return b
}

var errInvalidHeader = errors.New("invalid frame header")

// Decode validates exactly one header, matching C++ structural validation.
func Decode(b []byte) (Header, error) {
	if len(b) != HeaderSize || binary.BigEndian.Uint32(b[0:4]) != 0x46414e31 || b[4] != 1 || b[5] < Announce || b[5] > Reject || b[6] > 1 || b[7] > 1 {
		return Header{}, errInvalidHeader
	}
	return Header{
		Type: b[5], Critical: b[6] == 1, Credit: b[7] == 1,
		ID: binary.BigEndian.Uint64(b[8:16]), Bytes: binary.BigEndian.Uint32(b[16:20]),
		Hash: binary.BigEndian.Uint32(b[20:24]), IntendedNS: binary.BigEndian.Uint64(b[24:32]),
	}, nil
}

// ReadHeader consumes exactly one header; the owner sets any I/O deadlines.
func ReadHeader(r io.Reader) (Header, error) {
	var b [HeaderSize]byte
	if _, err := io.ReadFull(r, b[:]); err != nil {
		return Header{}, err
	}
	return Decode(b[:])
}

// WriteHeader writes one header; the owner sets any I/O deadlines.
func WriteHeader(w io.Writer, h Header) error {
	b := Encode(h)
	n, err := w.Write(b[:])
	if err != nil {
		return err
	}
	if n != len(b) {
		return io.ErrShortWrite
	}
	return nil
}

// Checksum computes FNV-1a over the payload only.
func Checksum(payload []byte) uint32 {
	h := uint32(2166136261)
	for _, b := range payload {
		h ^= uint32(b)
		h *= 16777619
	}
	return h
}

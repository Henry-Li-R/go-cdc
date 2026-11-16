// Generate boundary oracles only. This program is never used for C++ timings.
package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"crypto/sha3"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"

	"github.com/buildbarn/go-cdc"
)

type request struct {
	Path   string  `json:"path"`
	N      int     `json:"n"`
	H      int     `json:"h"`
	Seed   *string `json:"seed"`
	Buffer int     `json:"buffer"`
	Block  int     `json:"block"`
}

type shortReader struct {
	r *bytes.Reader
	n int
}

func (r shortReader) Read(p []byte) (int, error) {
	return r.r.Read(p[:min(len(p), r.n)])
}

type response struct {
	Request request  `json:"request"`
	SHA256  string   `json:"sha256"`
	Gear    []string `json:"gear"`
	Lengths []int    `json:"lengths"`
	Hashes  []string `json:"chunk_sha256"`
}

func generate(q request) response {
	if q.N < 64 || q.H < 0 || q.N > (int(^uint(0)>>1)-q.H)/2 {
		panic("Invalid n/h")
	}
	peek := 2*q.N + q.H
	if q.Buffer == 0 {
		q.Buffer = peek
	}
	if q.Buffer < peek {
		panic("Buffer is smaller than lookahead")
	}
	data, err := os.ReadFile(q.Path)
	if err != nil {
		panic(err)
	}
	checksum := sha256.Sum256(data)
	r := response{Request: q, SHA256: hex.EncodeToString(checksum[:]), Lengths: []int{}, Hashes: []string{}}
	gear := &cdc.FastContentDefinedChunkerGearTable
	if q.Seed == nil {
		// Extract the literal default table without changing the library API.
		source, err := os.ReadFile("gear_table.go")
		if err != nil {
			panic(err)
		}
		for _, v := range regexp.MustCompile(`0x[0-9a-f]+`).FindAllString(string(source), -1) {
			n, err := strconv.ParseUint(v[2:], 16, 64)
			if err != nil {
				panic(err)
			}
			r.Gear = append(r.Gear, fmt.Sprintf("%016x", n))
		}
	} else {
		seed := []byte(*q.Seed)
		gear = cdc.NewSeededGearTable(seed)
		xof := sha3.NewCSHAKE128(nil, []byte("c647d5de-0fff-40e6-963c-814bc404a64d"))
		if _, err := xof.Write(seed); err != nil {
			panic(err)
		}
		var values [2048]byte
		if _, err := io.ReadFull(xof, values[:]); err != nil {
			panic(err)
		}
		for i := 0; i < 256; i++ {
			r.Gear = append(r.Gear, fmt.Sprintf("%016x", binary.LittleEndian.Uint64(values[8*i:])))
		}
	}
	if len(r.Gear) != 256 {
		panic("Expected 256 Gear values")
	}
	constructors := []func(*cdc.GearTable, int, int) cdc.ContentDefinedChunker{
		cdc.NewSimpleRepMaxContentDefinedChunker, cdc.NewRepMaxContentDefinedChunker,
	}
	var expected []int
	for implementation, constructor := range constructors {
		var input io.Reader = bytes.NewReader(data)
		if q.Block > 0 {
			input = shortReader{bytes.NewReader(data), q.Block}
		}
		reader := constructor(gear, q.N, q.H).NewChunkReader(bufio.NewReaderSize(input, q.Buffer))
		lengths := []int{}
		offset := 0
		for {
			chunk, err := reader.ReadNextChunk()
			if err == io.EOF {
				break
			}
			if err != nil {
				panic(err)
			}
			if len(chunk) == 0 || len(chunk) >= 2*q.N || (len(data) >= q.N && len(chunk) < q.N) || offset+len(chunk) > len(data) || !bytes.Equal(chunk, data[offset:offset+len(chunk)]) {
				panic("Independent Go reconstruction/bounds check failed")
			}
			lengths = append(lengths, len(chunk))
			if implementation == 0 {
				hash := sha256.Sum256(chunk)
				r.Hashes = append(r.Hashes, hex.EncodeToString(hash[:]))
			}
			offset += len(chunk)
		}
		if offset != len(data) {
			panic("Incomplete Go coverage")
		}
		if implementation == 0 {
			expected = lengths
		} else if !equal(expected, lengths) {
			panic("Go simple/optimized disagree")
		}
	}
	r.Lengths = expected
	return r
}

func equal(a, b []int) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

func main() {
	decoder := json.NewDecoder(os.Stdin)
	encoder := json.NewEncoder(os.Stdout)
	for {
		var q request
		if err := decoder.Decode(&q); err == io.EOF {
			break
		} else if err != nil {
			panic(err)
		}
		if err := encoder.Encode(generate(q)); err != nil {
			panic(err)
		}
	}
}

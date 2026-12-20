package main

import (
	"archive/zip"
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func exampleArchive(t *testing.T, name string) []byte {
	t.Helper()
	var payload bytes.Buffer
	writer := zip.NewWriter(&payload)
	f, err := writer.Create(name)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = f.Write([]byte("fixture")); err != nil {
		t.Fatal(err)
	}
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}
	return payload.Bytes()
}

func TestInstallRuntimeReusesCompletePayload(t *testing.T) {
	data := t.TempDir()
	payload := exampleArchive(t, "python.exe")
	folder, err := installRuntime(data, payload)
	if err != nil {
		t.Fatal(err)
	}
	contents, err := os.ReadFile(filepath.Join(folder, "python.exe"))
	if err != nil || string(contents) != "fixture" {
		t.Fatalf("unexpected runtime content: %q, %v", contents, err)
	}
	again, err := installRuntime(data, payload)
	if err != nil || again != folder {
		t.Fatalf("runtime was not reused: %s, %v", again, err)
	}
}

func TestInstallRuntimeRejectsEscapingArchiveMember(t *testing.T) {
	if _, err := installRuntime(t.TempDir(), exampleArchive(t, "../outside")); err == nil {
		t.Fatal("expected an escaping archive entry to be rejected")
	}
}

package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

func installRuntime(data string, payload []byte) (string, error) {
	digest := sha256.Sum256(payload)
	target := filepath.Join(data, "runtime-"+fmt.Sprintf("%x", digest[:8]))
	python := filepath.Join(target, "python.exe")
	if _, err := os.Stat(python); err == nil {
		return target, nil
	}
	archive, err := zip.NewReader(bytes.NewReader(payload), int64(len(payload)))
	if err != nil {
		return "", err
	}
	stage, err := os.MkdirTemp(data, ".runtime-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(stage)
	for _, entry := range archive.File {
		if !filepath.IsLocal(entry.Name) || !entry.Mode().IsRegular() {
			return "", fmt.Errorf("invalid bundled entry: %s", entry.Name)
		}
		path := filepath.Join(stage, filepath.FromSlash(entry.Name))
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			return "", err
		}
		if err := unpack(entry, path); err != nil {
			return "", err
		}
	}
	if _, err := os.Stat(filepath.Join(stage, "python.exe")); err != nil {
		return "", err
	}
	if err := os.Rename(stage, target); err != nil {
		if _, installed := os.Stat(python); installed != nil {
			return "", err
		}
	}
	return target, nil
}

func unpack(entry *zip.File, path string) error {
	input, err := entry.Open()
	if err != nil {
		return err
	}
	defer input.Close()
	output, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, copyErr := io.Copy(output, input)
	closeErr := output.Close()
	if copyErr != nil {
		return copyErr
	}
	return closeErr
}

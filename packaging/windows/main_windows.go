package main

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed runtime.zip
var runtimeZIP []byte

const appVersion = "windows-app-4"
const appURL = "http://127.0.0.1:8765"
const noConsole = 0x08000000

type healthResponse struct {
	App     string `json:"app"`
	Release string `json:"release"`
}

var localHTTP = &http.Client{
	Timeout: 750 * time.Millisecond,
	Transport: &http.Transport{DialContext: (&net.Dialer{
		Timeout: 450 * time.Millisecond,
	}).DialContext},
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}

func health(url string) healthResponse {
	response, err := localHTTP.Get(url + "/health")
	if err != nil {
		return healthResponse{}
	}
	defer response.Body.Close()
	var result healthResponse
	if response.StatusCode != http.StatusOK ||
		json.NewDecoder(io.LimitReader(response.Body, 2048)).Decode(&result) != nil {
		return healthResponse{}
	}
	return result
}

func main() {
	args := os.Args[1:]
	checkOnly := len(args) == 1 && args[0] == "--smoke"
	local := os.Getenv("LOCALAPPDATA")
	if local == "" {
		fail(errors.New("Windows chưa cung cấp thư mục dữ liệu cục bộ."), "", checkOnly)
	}
	data := filepath.Join(local, "HOC90")
	logFile := filepath.Join(data, "launcher.log")
	if err := launch(data, logFile, checkOnly); err != nil {
		fail(err, logFile, checkOnly)
	}
}

func launch(data, logFile string, checkOnly bool) error {
	if err := os.MkdirAll(data, 0700); err != nil {
		return fmt.Errorf("Không tạo được thư mục dữ liệu HỌC 90: %w", err)
	}
	url := appURL
	if checkOnly {
		listener, err := net.Listen("tcp4", "127.0.0.1:0")
		if err != nil {
			return err
		}
		url = "http://" + listener.Addr().String()
		listener.Close()
	} else if existing := health(url); existing.App == "HOC90 Desktop" {
		if existing.Release == appVersion {
			return openApp(url)
		}
		return errors.New("Bản HỌC 90 cũ còn chạy. Hãy đóng cửa sổ lệnh cũ hoặc khởi động lại máy, rồi mở HOC90.exe.")
	}
	folder, err := installRuntime(data, runtimeZIP)
	if err != nil {
		return fmt.Errorf("Không giải nén được thành phần đi kèm: %w", err)
	}
	log, err := os.OpenFile(logFile, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0600)
	if err != nil {
		return fmt.Errorf("Không ghi được nhật ký khởi động: %w", err)
	}
	defer log.Close()
	port := url[strings.LastIndex(url, ":")+1:]
	cmd := exec.Command(filepath.Join(folder, "python.exe"),
		"-u", "-m", "medical_learning_system.desktop.server", "--no-browser", "--port", port)
	cmd.Dir = folder
	cmd.Env = append(os.Environ(), "HOC90_DATA_DIR="+data, "HOC90_PORTABLE_PDF=1")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: noConsole}
	cmd.Stdout, cmd.Stderr = log, log
	if err := cmd.Start(); err != nil {
		return fmt.Errorf("Không khởi động được HỌC 90: %w", err)
	}
	defer cmd.Process.Release()
	started := false
	defer func() {
		if checkOnly || !started {
			cmd.Process.Kill()
		}
	}()
	for deadline := time.Now().Add(25 * time.Second); time.Now().Before(deadline); {
		current := health(url)
		if current.App == "HOC90 Desktop" && current.Release == appVersion {
			started = true
			if checkOnly {
				return verifyRuntime(url, folder, log)
			}
			return openApp(url)
		}
		time.Sleep(175 * time.Millisecond)
	}
	return errors.New("HỌC 90 chưa mở được trong 25 giây. Hãy kiểm tra launcher.log để biết nguyên nhân.")
}

func verifyRuntime(url, folder string, log io.Writer) error {
	reply, err := localHTTP.Get(url + "/")
	if err != nil {
		return err
	}
	defer reply.Body.Close()
	body, err := io.ReadAll(io.LimitReader(reply.Body, 256*1024))
	if err != nil || reply.StatusCode != http.StatusOK || !bytes.Contains(body, []byte("Tiếp tục ở app khác")) {
		return errors.New("the packaged interface did not load")
	}
	script, err := localHTTP.Get(url + "/roadmap.js")
	if err != nil {
		return err
	}
	defer script.Body.Close()
	body, err = io.ReadAll(io.LimitReader(script.Body, 64*1024))
	if err != nil || script.StatusCode != http.StatusOK || !bytes.Contains(body, []byte("Đại lượng, đơn vị và tỉ lệ")) {
		return errors.New("the packaged roadmap did not load")
	}
	python := exec.Command(filepath.Join(folder, "python.exe"), "-c",
		"from io import BytesIO; from pypdf import PdfReader, PdfWriter; from googleapiclient.discovery import build; w=PdfWriter(); w.add_blank_page(width=100,height=100); f=BytesIO(); w.write(f); assert len(PdfReader(f).pages)==1")
	python.Dir = folder
	python.Stdout, python.Stderr = log, log
	python.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: noConsole}
	if err := python.Run(); err != nil {
		return fmt.Errorf("embedded PDF and Drive dependency check failed: %w", err)
	}
	fmt.Fprintln(log, "HOC90 Windows smoke test passed.")
	return nil
}

func browserFolder() string {
	// Preserve data in the original browser profile when Edge or Chrome is the Windows default.
	const keyPath = `Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice`
	proc := syscall.NewLazyDLL("Advapi32.dll").NewProc("RegGetValueW")
	if proc.Find() != nil {
		return ""
	}
	key, _ := syscall.UTF16PtrFromString(keyPath)
	entry, _ := syscall.UTF16PtrFromString("ProgId")
	var value [256]uint16
	size := uint32(len(value) * 2)
	const currentUser = ^uintptr(0x7ffffffe)
	const stringOnly = 2
	code, _, _ := proc.Call(currentUser, uintptr(unsafe.Pointer(key)), uintptr(unsafe.Pointer(entry)),
		stringOnly, 0, uintptr(unsafe.Pointer(&value[0])), uintptr(unsafe.Pointer(&size)))
	if code != 0 {
		return ""
	}
	return strings.ToLower(syscall.UTF16ToString(value[:]))
}

func openApp(url string) error {
	edge := filepath.Join("Microsoft", "Edge", "Application", "msedge.exe")
	chrome := filepath.Join("Google", "Chrome", "Application", "chrome.exe")
	browsers := []string{edge, chrome}
	if strings.HasPrefix(browserFolder(), "chrome") {
		browsers = []string{chrome, edge}
	}
	for _, browser := range browsers {
		for _, env := range []string{"LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles", "ProgramW6432"} {
			if root := os.Getenv(env); root != "" {
				candidate := filepath.Join(root, browser)
				if _, err := os.Stat(candidate); err != nil {
					continue
				}
				command := exec.Command(candidate, "--app="+url)
				if err := command.Start(); err == nil {
					return command.Process.Release()
				}
			}
		}
	}
	proc := syscall.NewLazyDLL("Shell32.dll").NewProc("ShellExecuteW")
	open, _ := syscall.UTF16PtrFromString("open")
	address, _ := syscall.UTF16PtrFromString(url)
	code, _, _ := proc.Call(0, uintptr(unsafe.Pointer(open)), uintptr(unsafe.Pointer(address)), 0, 0, 1)
	if code <= 32 {
		return fmt.Errorf("HỌC 90 đã chạy. Mở địa chỉ này bằng trình duyệt: %s", url)
	}
	return nil
}

func fail(err error, log string, checkOnly bool) {
	message := err.Error()
	if log != "" {
		message += "\n\nNhật ký: " + log
	}
	fmt.Fprintln(os.Stderr, message)
	if !checkOnly {
		box := syscall.NewLazyDLL("User32.dll").NewProc("MessageBoxW")
		text, _ := syscall.UTF16PtrFromString(message)
		title, _ := syscall.UTF16PtrFromString("HỌC 90")
		box.Call(0, uintptr(unsafe.Pointer(text)), uintptr(unsafe.Pointer(title)), 0x10)
	}
	os.Exit(1)
}

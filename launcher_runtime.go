package main

import (
	"archive/zip"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

//go:embed VERSION browser.py capture_pages.py capture_report.py config.py console_text.py edge_capture.py report.py word_report.py windows_capture.py layout.docx layout.pptx *.example.json
var application embed.FS

//go:embed windows-packages.json
var packageManifest []byte

var offlineBuild bool

const pythonPathConfig = "python314.zip\n.\nLib\\site-packages\n"
const installedMarker = "INSTALLATION_COMPLETE"

type runtimePackage struct {
	Name          string   `json:"name"`
	URL           string   `json:"url"`
	Checksum      string   `json:"sha256"`
	Size          int64    `json:"size"`
	Directory     string   `json:"directory"`
	RequiredFiles []string `json:"required_files"`
}

type windowsPackages struct {
	Runtime          []runtimePackage `json:"runtime"`
	Browser          []runtimePackage `json:"browser"`
	RuntimeCacheHash string           `json:"runtime_cache_sha256"`
	BrowserCacheHash string           `json:"browser_cache_sha256"`
	BrowserVersion   string           `json:"browser_version"`
}

type offlineBundle struct {
	executable string
	file       *os.File
	archive    *zip.Reader
}

func (bundle *offlineBundle) close() {
	if bundle.file != nil {
		bundle.file.Close()
	}
}

// Open the ZIP appended to the executable only when an archive needs installing.
func (bundle *offlineBundle) packageReader(pkg runtimePackage) (*io.SectionReader, error) {
	if bundle.archive == nil {
		file, err := os.Open(bundle.executable)
		if err != nil {
			return nil, err
		}
		info, err := file.Stat()
		if err != nil {
			file.Close()
			return nil, err
		}
		archive, err := zip.NewReader(file, info.Size())
		if err != nil {
			file.Close()
			return nil, fmt.Errorf(consoleText("EXE에 포함된 폐쇄망 패키지를 읽을 수 없습니다: %w", "Could not read the offline packages in the EXE: %w"), err)
		}
		bundle.file, bundle.archive = file, archive
	}
	name := path.Base(pkg.URL)
	for _, member := range bundle.archive.File {
		if member.Name != name {
			continue
		}
		if member.Method != zip.Store || member.CompressedSize64 != uint64(pkg.Size) ||
			member.UncompressedSize64 != uint64(pkg.Size) {
			return nil, fmt.Errorf(consoleText("EXE에 포함된 패키지 형식 또는 크기가 일치하지 않습니다: %s", "The embedded package format or size is incorrect: %s"), name)
		}
		offset, err := member.DataOffset()
		if err != nil {
			return nil, err
		}
		return io.NewSectionReader(bundle.file, offset, pkg.Size), nil
	}
	return nil, fmt.Errorf(consoleText("EXE에 포함된 패키지를 찾지 못했습니다: %s", "Could not find the embedded package: %s"), name)
}

func applicationFiles() ([]string, error) {
	files, err := application.ReadDir(".")
	if err != nil {
		return nil, err
	}
	names := make([]string, 0, len(files))
	for _, file := range files {
		names = append(names, file.Name())
	}
	return names, nil
}

// Cache digests are pinned in the EXE. Include names as well as contents so an
// unexpected DLL, Python module, or browser component invalidates the cache.
func fileDigestRecord(name string, digest []byte) string {
	return fmt.Sprintf("%x  %s\n", digest, name)
}

func cacheDigest(records []string) string {
	sort.Strings(records)
	digest := sha256.New()
	for _, record := range records {
		io.WriteString(digest, record)
	}
	return fmt.Sprintf("%x", digest.Sum(nil))
}

func prepareApplication(cache string, files []string) (string, error) {
	records := make([]string, 0, len(files))
	for _, file := range files {
		data, err := application.ReadFile(file)
		if err != nil {
			return "", err
		}
		digest := sha256.Sum256(data)
		records = append(records, fileDigestRecord(file, digest[:]))
	}
	return prepareCacheDirectory(cache, "app", cacheDigest(records), func(staging string) error {
		for _, file := range files {
			data, err := application.ReadFile(file)
			if err != nil {
				return err
			}
			if err := writeNewFile(filepath.Join(staging, file), data); err != nil {
				return err
			}
		}
		return nil
	})
}

func prepareRuntime(cache string, packages windowsPackages, bundle *offlineBundle) (string, error) {
	fmt.Println(consoleText("Python·Playwright·greenlet 캐시 무결성 확인 중", "Checking Python, Playwright, and greenlet cache integrity"))
	return preparePackageDirectory(cache, "runtime", packages.RuntimeCacheHash, packages.Runtime, bundle, func(staging string) error {
		if err := os.WriteFile(filepath.Join(staging, "python314._pth"), []byte(pythonPathConfig), 0600); err != nil {
			return err
		}
		return writeNewFile(filepath.Join(staging, installedMarker), nil)
	})
}

func prepareBrowsers(cache string, packages windowsPackages, bundle *offlineBundle) (string, error) {
	fmt.Println(consoleText("캡처용 Chromium 캐시 무결성 확인 중", "Checking the Chromium capture cache integrity"))
	return preparePackageDirectory(cache, "browsers", packages.BrowserCacheHash, packages.Browser, bundle, func(staging string) error {
		for _, pkg := range packages.Browser {
			if err := writeNewFile(filepath.Join(staging, filepath.FromSlash(pkg.Directory), installedMarker), nil); err != nil {
				return err
			}
		}
		return writeNewFile(filepath.Join(staging, installedMarker), nil)
	})
}

func preparePackageDirectory(cache, name, expected string, packages []runtimePackage, bundle *offlineBundle, finish func(string) error) (string, error) {
	return prepareCacheDirectory(cache, name, expected, func(staging string) error {
		client := &http.Client{Timeout: 10 * time.Minute}
		for _, pkg := range packages {
			if err := installPackage(client, pkg, staging, bundle); err != nil {
				return fmt.Errorf(consoleText("%s 준비 실패: %w", "Could not prepare %s: %w"), pkg.Name, err)
			}
		}
		return finish(staging)
	})
}

func cacheMatches(directory, expected string) bool {
	var records []string
	err := filepath.WalkDir(directory, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.IsDir() {
			return nil
		}
		if !entry.Type().IsRegular() {
			return fs.ErrInvalid
		}
		relative, err := filepath.Rel(directory, path)
		if err != nil {
			return err
		}
		file, err := os.Open(path)
		if err != nil {
			return err
		}
		digest := sha256.New()
		_, err = io.Copy(digest, file)
		closeErr := file.Close()
		if err != nil {
			return err
		}
		if closeErr != nil {
			return closeErr
		}
		records = append(records, fileDigestRecord(filepath.ToSlash(relative), digest.Sum(nil)))
		return nil
	})
	return err == nil && cacheDigest(records) == expected
}

func prepareCacheDirectory(cache, label, expected string, build func(string) error) (string, error) {
	checksum, err := hex.DecodeString(expected)
	if err != nil || len(checksum) != sha256.Size {
		return "", consoleError("캐시 검증 정보가 올바르지 않습니다", "The cache verification manifest is invalid.")
	}
	name := label + "-" + expected[:20]
	destination := filepath.Join(cache, name)
	if cacheMatches(destination, expected) {
		return destination, nil
	}
	entries, err := os.ReadDir(cache)
	if err != nil && !os.IsNotExist(err) {
		return "", err
	}
	for _, entry := range entries {
		if entry.IsDir() && strings.HasPrefix(entry.Name(), name+"-repair-") {
			candidate := filepath.Join(cache, entry.Name())
			if cacheMatches(candidate, expected) {
				return candidate, nil
			}
		}
	}
	if err := os.MkdirAll(cache, 0700); err != nil {
		return "", err
	}
	staging, err := os.MkdirTemp(cache, "pending-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(staging)
	if err := build(staging); err != nil {
		return "", err
	}
	if !cacheMatches(staging, expected) {
		return "", fmt.Errorf(consoleText("설치한 파일의 무결성을 확인할 수 없습니다: %s", "Installed files failed their integrity check: %s"), label)
	}
	// A replacement gets a fresh directory. Another running process may still
	// hold files from the previous directory open on Windows.
	if _, err := os.Lstat(destination); err == nil {
		destination += "-repair-" + strings.TrimPrefix(filepath.Base(staging), "pending-")
	} else if !os.IsNotExist(err) {
		return "", err
	}
	if err := os.Rename(staging, destination); err != nil {
		if cacheMatches(destination, expected) {
			return destination, nil
		}
		return "", err
	}
	return destination, nil
}

func installPackage(client *http.Client, pkg runtimePackage, staging string, bundle *offlineBundle) error {
	if bundle != nil {
		fmt.Printf(consoleText("%s 설치 중\n", "Installing %s\n"), pkg.Name)
		archive, err := bundle.packageReader(pkg)
		if err != nil {
			return err
		}
		return verifyAndExtract(pkg, archive, archive, staging, io.Discard)
	}

	fmt.Printf(consoleText("%s 다운로드 및 설치 중\n", "Downloading and installing %s\n"), pkg.Name)
	response, err := client.Get(pkg.URL)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK || response.Request.URL.Scheme != "https" {
		return fmt.Errorf(consoleText("공식 다운로드 서버에서 패키지를 받지 못했습니다 (%s)", "Could not download the package from the official server (%s)"), response.Status)
	}
	download, err := os.CreateTemp(staging, "download-")
	if err != nil {
		return err
	}
	defer os.Remove(download.Name())
	defer download.Close()
	return verifyAndExtract(pkg, response.Body, download, staging, download)
}

func verifyAndExtract(pkg runtimePackage, source io.Reader, content io.ReaderAt, staging string, copyTo io.Writer) error {
	digest := sha256.New()
	size, err := io.Copy(io.MultiWriter(copyTo, digest), io.LimitReader(source, pkg.Size+1))
	if err != nil {
		return err
	}
	if size != pkg.Size || fmt.Sprintf("%x", digest.Sum(nil)) != pkg.Checksum {
		return consoleError("패키지의 크기 또는 SHA-256이 일치하지 않습니다", "The package size or SHA-256 hash does not match.")
	}
	archive, err := zip.NewReader(content, size)
	if err != nil {
		return err
	}
	return extractPackage(archive, filepath.Join(staging, filepath.FromSlash(pkg.Directory)))
}

func extractPackage(archive *zip.Reader, folder string) error {
	for _, member := range archive.File {
		relative, err := filepath.Localize(strings.TrimSuffix(member.Name, "/"))
		if err != nil {
			return err
		}
		path := filepath.Join(folder, relative)
		if member.FileInfo().IsDir() {
			if err := os.MkdirAll(path, 0700); err != nil {
				return err
			}
			continue
		}
		if !member.Mode().IsRegular() {
			return fmt.Errorf(consoleText("압축 파일에서 지원되지 않는 항목입니다: %s", "Unsupported entry in the package archive: %s"), member.Name)
		}
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			return err
		}
		if err := extractFile(member, path); err != nil {
			return err
		}
	}
	return nil
}

func extractFile(member *zip.File, path string) error {
	source, err := member.Open()
	if err != nil {
		return err
	}
	defer source.Close()
	file, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, err = io.Copy(file, source)
	closeErr := file.Close()
	if err != nil {
		return err
	}
	return closeErr
}

func writeNewFile(path string, data []byte) error {
	file, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, err = file.Write(data)
	closeErr := file.Close()
	if err != nil {
		os.Remove(path)
		return err
	}
	if closeErr != nil {
		os.Remove(path)
	}
	return closeErr
}

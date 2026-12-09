package main

import (
	"archive/zip"
	"crypto/sha256"
	"embed"
	"fmt"
	"io"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"strings"
	"time"
)

//go:embed browser.py capture_pages.py capture_report.py config.py console_text.py edge_capture.py report.py word_report.py windows_capture.py layout.docx layout.pptx *.example.json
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
	Runtime []runtimePackage `json:"runtime"`
	Browser []runtimePackage `json:"browser"`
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

func applicationKey(seed string, files []string, readFile func(string) ([]byte, error)) (string, error) {
	digest := sha256.New()
	io.WriteString(digest, seed)
	for _, file := range files {
		data, err := readFile(file)
		if err != nil {
			return "", err
		}
		io.WriteString(digest, file)
		digest.Write(data)
	}
	return fmt.Sprintf("%x", digest.Sum(nil)[:10]), nil
}

func prepareApplication(cache string, files []string) (string, error) {
	key, err := applicationKey("", files, application.ReadFile)
	if err != nil {
		return "", err
	}
	return prepareCacheDirectory(cache, "app-"+key, files, func(staging string) error {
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

func packageFiles(packages []runtimePackage) []string {
	var files []string
	for _, pkg := range packages {
		for _, file := range pkg.RequiredFiles {
			files = append(files, filepath.Join(filepath.FromSlash(pkg.Directory), filepath.FromSlash(file)))
		}
	}
	return files
}

func legacyRuntime(cache, seed string, applicationFiles, required []string) (string, error) {
	entries, err := os.ReadDir(cache)
	if os.IsNotExist(err) {
		return "", nil
	}
	if err != nil {
		return "", err
	}
	// Older EXEs included the app files in the digest, before console_text.py was added.
	legacyFiles := make([]string, 0, len(applicationFiles))
	for _, file := range applicationFiles {
		if file != "console_text.py" {
			legacyFiles = append(legacyFiles, file)
		}
	}
	for _, entry := range entries {
		name := entry.Name()
		if !entry.IsDir() || !strings.HasPrefix(name, "runtime-") || len(name) != len("runtime-")+20 {
			continue
		}
		directory := filepath.Join(cache, name)
		if ready, err := cacheFilesReady(directory, required); err != nil || !ready {
			continue
		}
		key, err := applicationKey(seed, legacyFiles, func(file string) ([]byte, error) {
			return os.ReadFile(filepath.Join(directory, file))
		})
		if err == nil && name == "runtime-"+key {
			return directory, nil
		}
	}
	return "", nil
}

func prepareRuntime(cache string, packages []runtimePackage, appFiles []string, bundle *offlineBundle) (string, error) {
	fmt.Println(consoleText("Python·Playwright·greenlet 패키지 설치 여부 확인 중", "Checking for installed Python, Playwright, and greenlet packages"))
	var seed strings.Builder
	seed.WriteString(pythonPathConfig)
	for _, pkg := range packages {
		seed.WriteString(pkg.Checksum)
	}
	digest := sha256.Sum256([]byte(seed.String()))
	name := fmt.Sprintf("runtime-packages-%x", digest[:10])
	required := append(packageFiles(packages), "python314._pth")
	readyFiles := append([]string{installedMarker}, required...)
	directory, err := findPreparedCache(cache, name, readyFiles)
	if err != nil {
		return "", err
	}
	if directory == "" {
		directory, err = legacyRuntime(cache, seed.String(), appFiles, required)
		if err != nil {
			return "", err
		}
	}
	if directory != "" {
		fmt.Println(consoleText("Python·Playwright·greenlet 설치 확인 완료. 설치를 건너뜁니다.", "Python, Playwright, and greenlet are already installed. Skipping installation."))
		return directory, nil
	}
	return preparePackageDirectory(cache, name, readyFiles, packages, bundle, func(staging string) error {
		if err := os.WriteFile(filepath.Join(staging, "python314._pth"), []byte(pythonPathConfig), 0600); err != nil {
			return err
		}
		return writeNewFile(filepath.Join(staging, installedMarker), nil)
	})
}

func prepareOfflineBrowsers(cache string, packages []runtimePackage, bundle *offlineBundle) (string, error) {
	fmt.Println(consoleText("캡처용 Chromium 패키지 설치 여부 확인 중", "Checking for the installed Chromium capture package"))
	digest := sha256.New()
	readyFiles := append(packageFiles(packages), installedMarker)
	for _, pkg := range packages {
		io.WriteString(digest, pkg.Checksum)
		io.WriteString(digest, pkg.Directory)
		readyFiles = append(readyFiles, filepath.Join(filepath.FromSlash(pkg.Directory), installedMarker))
	}
	name := fmt.Sprintf("offline-browsers-%x", digest.Sum(nil)[:10])
	directory, err := findPreparedCache(cache, name, readyFiles)
	if err != nil {
		return "", err
	}
	if directory != "" {
		fmt.Println(consoleText("캡처용 Chromium 패키지 설치 확인 완료. 설치를 건너뜁니다.", "Chromium capture package is already installed. Skipping installation."))
		return directory, nil
	}
	return preparePackageDirectory(cache, name, readyFiles, packages, bundle,
		func(staging string) error {
			for _, pkg := range packages {
				if err := writeNewFile(filepath.Join(staging, filepath.FromSlash(pkg.Directory), installedMarker), nil); err != nil {
					return err
				}
			}
			return writeNewFile(filepath.Join(staging, installedMarker), nil)
		})
}

func preparePackageDirectory(cache, name string, files []string, packages []runtimePackage, bundle *offlineBundle, finish func(string) error) (string, error) {
	return prepareCacheDirectory(cache, name, files, func(staging string) error {
		client := &http.Client{Timeout: 10 * time.Minute}
		for _, pkg := range packages {
			if err := installPackage(client, pkg, staging, bundle); err != nil {
				return fmt.Errorf(consoleText("%s 준비 실패: %w", "Could not prepare %s: %w"), pkg.Name, err)
			}
		}
		return finish(staging)
	})
}

func cacheFilesReady(directory string, files []string) (bool, error) {
	for _, file := range files {
		info, err := os.Stat(filepath.Join(directory, file))
		if os.IsNotExist(err) {
			return false, nil
		}
		if err != nil {
			return false, err
		}
		if !info.Mode().IsRegular() || (info.Size() == 0 && filepath.Base(file) != installedMarker) {
			return false, nil
		}
	}
	return true, nil
}

func findPreparedCache(cache, name string, files []string) (string, error) {
	destination := filepath.Join(cache, name)
	ready, err := cacheFilesReady(destination, files)
	if err != nil {
		return "", err
	}
	if ready {
		return destination, nil
	}
	entries, err := os.ReadDir(cache)
	if os.IsNotExist(err) {
		return "", nil
	}
	if err != nil {
		return "", err
	}
	for _, entry := range entries {
		if !entry.IsDir() || !strings.HasPrefix(entry.Name(), name+"-repair-") {
			continue
		}
		directory := filepath.Join(cache, entry.Name())
		ready, err := cacheFilesReady(directory, files)
		if err != nil {
			return "", err
		}
		if ready {
			return directory, nil
		}
	}
	return "", nil
}

func prepareCacheDirectory(cache, name string, files []string, build func(string) error) (string, error) {
	if directory, err := findPreparedCache(cache, name, files); err != nil || directory != "" {
		return directory, err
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
	if ready, err := cacheFilesReady(staging, files); err != nil {
		return "", err
	} else if !ready {
		return "", fmt.Errorf(consoleText("설치한 파일을 확인할 수 없습니다: %s", "Could not verify the installed file: %s"), name)
	}
	destination := filepath.Join(cache, name)
	if err := os.Rename(staging, destination); err != nil {
		if existing, checkErr := findPreparedCache(cache, name, files); checkErr != nil || existing != "" {
			return existing, checkErr
		}
		if _, statErr := os.Stat(destination); statErr != nil {
			return "", err
		}
		// Keep the incomplete cache untouched and publish a separate verified installation.
		destination += "-repair-" + strings.TrimPrefix(filepath.Base(staging), "pending-")
		if err := os.Rename(staging, destination); err != nil {
			return "", err
		}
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

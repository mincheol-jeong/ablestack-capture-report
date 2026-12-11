package main

import (
	"bufio"
	"bytes"
	"cmp"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
)

var detectedWindowsVersion string

const runPackagedScript = `import os, runpy, sys
script = sys.argv.pop(1)
sys.path.insert(0, os.path.dirname(script))
runpy.run_path(script, run_name="__main__")`

type executionOptions struct {
	Browser        string `json:"browser,omitempty"`
	NetworkMode    string `json:"network_mode,omitempty"`
	WindowsVersion string `json:"windows_version,omitempty"`
}

func (options executionOptions) validate() error {
	if options.Browser != "" && options.Browser != "auto" && options.Browser != "chrome" && options.Browser != "edge" {
		return consoleError("브라우저는 auto, chrome, edge 중 하나를 지정합니다", "Choose auto, chrome, or edge for --browser.")
	}
	if options.NetworkMode != "" && options.NetworkMode != "offline" && options.NetworkMode != "online" {
		return consoleError("네트워크 모드는 offline 또는 online을 지정합니다", "Choose offline or online for --network.")
	}
	if options.WindowsVersion != "" && !validWindowsVersion(options.WindowsVersion) {
		return consoleError("Windows 버전은 auto, 10, 11 중 하나를 지정합니다", "Choose auto, 10, or 11 for --windows.")
	}
	return nil
}

func defaultNetworkMode() string {
	if offlineBuild {
		return "offline"
	}
	return "online"
}

func validWindowsVersion(value string) bool {
	return value == "auto" || value == "10" || value == "11"
}

func main() {
	input := bufio.NewReader(os.Stdin)
	interactive := len(os.Args) == 1
	var code int
	var err error
	if runtime.GOOS == "linux" {
		code, err = runLinux(input)
	} else {
		code, err = run(input)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, consoleText("실행 오류:", "Error:"), err)
	}
	if interactive && runtime.GOOS != "linux" {
		fmt.Print(consoleText("\nEnter 키를 누르면 창이 닫힙니다. ", "\nPress Enter to close this window. "))
		input.ReadString('\n')
	}
	os.Exit(code)
}

func run(input *bufio.Reader) (int, error) {
	config := flag.String("config", "", consoleText("직접 지정할 현장 설정 JSON (선택 사항)", "Optional path to a site configuration JSON"))
	output := flag.String("out", "", consoleText("결과 폴더 (기본값: EXE 옆 output)", "Results directory (default: output next to the EXE)"))
	check := flag.Bool("check", false, consoleText("설정과 캡처 목록 확인", "Validate the configuration and list capture targets"))
	install := flag.Bool("install", false, consoleText("필요한 패키지와 브라우저 준비", "Prepare the required packages and browser"))
	var overrides executionOptions
	flag.StringVar(&overrides.Browser, "browser", "", consoleText("캡처 브라우저 (auto, chrome, edge)", "Capture browser (auto, chrome, edge)"))
	flag.StringVar(&overrides.NetworkMode, "network", "", consoleText("패키지 준비 방식 (offline, online)", "Package installation mode (offline, online)"))
	flag.StringVar(&overrides.WindowsVersion, "windows", "", consoleText("Windows 버전 모드 (auto, 10, 11)", "Windows version mode (auto, 10, 11)"))
	operator := flag.String("operator", "", consoleText("이번 보고서의 작업자", "Operator for this report"))
	flag.Parse()
	if flag.NArg() != 0 {
		return 2, consoleError("설정 파일은 --config 옵션으로 지정합니다", "Specify the configuration file with --config.")
	}
	overrides.Browser = strings.ToLower(strings.TrimSpace(overrides.Browser))
	overrides.NetworkMode = strings.ToLower(strings.TrimSpace(overrides.NetworkMode))
	overrides.WindowsVersion = strings.ToLower(strings.TrimSpace(overrides.WindowsVersion))
	if err := overrides.validate(); err != nil {
		return 2, err
	}
	if !*install && *operator != "" && !textWithin(50)(*operator) {
		return 2, consoleError("작업자를 50자 이하로 입력하세요", "Enter an operator name of up to 50 characters.")
	}
	executable, err := os.Executable()
	if err != nil {
		return 2, err
	}
	folder := filepath.Dir(executable)
	if *output == "" {
		*output = filepath.Join(folder, "output")
	}
	outputPath, err := filepath.Abs(*output)
	if err != nil {
		return 2, err
	}
	configPath := "-"
	var settings executionOptions
	var session []byte
	if *config != "" {
		configPath, err = filepath.Abs(*config)
		if err != nil {
			return 2, err
		}
		settings, err = readSiteOptions(configPath)
		if err != nil {
			return 2, err
		}
	} else if !*install {
		site, err := promptForSite(input, overrides, *operator)
		if err != nil {
			return 2, err
		}
		settings = site.executionOptions
		session, err = json.Marshal(site)
		if err != nil {
			return 2, err
		}
		defer clear(session)
	}
	args := []string{configPath, "--out", outputPath}
	if *install {
		args = []string{"--prepare"}
	} else {
		if *check {
			args = append(args, "--check")
		}
		if *config != "" && *operator != "" {
			args = append(args, "--operator", *operator)
		}
	}
	execution := executionOptions{
		Browser:        cmp.Or(overrides.Browser, settings.Browser, "auto"),
		NetworkMode:    cmp.Or(overrides.NetworkMode, settings.NetworkMode, defaultNetworkMode()),
		WindowsVersion: cmp.Or(overrides.WindowsVersion, settings.WindowsVersion, "auto"),
	}
	if err := execution.validate(); err != nil {
		return 2, err
	}
	args = append(args, "--browser", execution.Browser)
	offline := execution.NetworkMode == "offline"
	var bundle *offlineBundle
	if offline {
		if !offlineBuild {
			return 2, consoleError("폐쇄망 실행에는 패키지가 포함된 CaptureReport.exe를 사용합니다", "Use the CaptureReport.exe that includes the required packages for offline operation.")
		}
		bundle = &offlineBundle{executable: executable}
		defer bundle.close()
	}
	version := execution.WindowsVersion
	if version == "auto" {
		version = detectedWindowsVersion
	}
	networkName := consoleText("인터넷 연결", "Online")
	if offline {
		networkName = consoleText("폐쇄망", "Offline")
	}
	windowsName := consoleText("Windows 버전 자동 감지", "Auto-detect Windows version")
	if version != "" {
		windowsName = fmt.Sprintf(consoleText("Windows %s 모드", "Windows %s mode"), version)
	}
	fmt.Printf(consoleText("실행 설정  %s / %s\n", "Run settings  %s / %s\n"), networkName, windowsName)

	userCache, err := os.UserCacheDir()
	if err != nil {
		return 2, err
	}
	cache := filepath.Join(userCache, "ABLESTACK", "CaptureReport")
	var packages windowsPackages
	if err := json.Unmarshal(packageManifest, &packages); err != nil {
		return 2, fmt.Errorf(consoleText("Windows 패키지 목록을 읽을 수 없습니다: %w", "Could not read the Windows package manifest: %w"), err)
	}
	files, err := applicationFiles()
	if err != nil {
		return 2, err
	}
	runtime, err := prepareRuntime(cache, packages, bundle)
	if err != nil {
		return 2, err
	}
	app, err := prepareApplication(cache, files)
	if err != nil {
		return 2, err
	}
	captureBrowser := ""
	if execution.Browser == "auto" && (!*check || *install) {
		browsers, err := prepareBrowsers(cache, packages, bundle)
		if err != nil {
			return 2, err
		}
		captureBrowser = filepath.Join(browsers, "chromium", "chrome-headless-shell-win64", "chrome-headless-shell.exe")
	}
	command := exec.Command(filepath.Join(runtime, "python.exe"),
		append([]string{"-X", "utf8", "-B", "-c", runPackagedScript, filepath.Join(app, "windows_capture.py")}, args...)...)
	command.Dir = runtime
	command.Env = append(os.Environ(), "ABLESTACK_CAPTURE_BROWSER="+captureBrowser,
		"ABLESTACK_CAPTURE_BROWSER_VERSION="+packages.BrowserVersion,
		"ABLESTACK_PREFER_EDGE="+strconv.FormatBool(version == "10"),
		consoleLanguageEnv+"="+consoleLanguage(),
		"DEBUG=", "PWDEBUG=", "PLAYWRIGHT_NODEJS_PATH=")
	return runCaptureCommand(command, session)
}

func runCaptureCommand(command *exec.Cmd, session []byte) (int, error) {
	command.Stdin, command.Stdout, command.Stderr = os.Stdin, os.Stdout, os.Stderr
	if session != nil {
		command.Stdin = bytes.NewReader(session)
	}
	if err := command.Run(); err != nil {
		if exited, ok := err.(*exec.ExitError); ok {
			return exited.ExitCode(), nil
		}
		return 2, fmt.Errorf(consoleText("캡처 프로그램 시작 실패: %w", "Could not start capture: %w"), err)
	}
	return 0, nil
}

func readSiteOptions(path string) (executionOptions, error) {
	var config executionOptions
	data, err := os.ReadFile(path)
	if err != nil {
		return config, err
	}
	if err := json.Unmarshal(bytes.TrimPrefix(data, []byte("\xef\xbb\xbf")), &config); err != nil {
		return config, fmt.Errorf(consoleText("설정 JSON을 읽을 수 없습니다: %w", "Could not read the configuration JSON: %w"), err)
	}
	return config, nil
}

package main

import (
	"bufio"
	"fmt"
	"net/netip"
	"os"
	"runtime"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"

	"golang.org/x/term"
)

type siteConfig struct {
	executionOptions
	Project        string                 `json:"project"`
	Operator       string                 `json:"operator"`
	DeploymentType string                 `json:"deployment_type"`
	CaptureDetails bool                   `json:"capture_details"`
	MasterHost     string                 `json:"master_host,omitempty"`
	Accounts       map[string]siteAccount `json:"accounts"`
	Hosts          []siteTarget           `json:"hosts"`
	Services       map[string]siteTarget  `json:"services"`
}

type siteAccount struct {
	Username string `json:"username"`
	Password string `json:"password"`
}

type siteTarget struct {
	Name              string `json:"name"`
	IP                string `json:"ip,omitempty"`
	Port              int    `json:"port,omitempty"`
	Scheme            string `json:"scheme,omitempty"`
	Account           string `json:"account"`
	AllowUntrustedTLS bool   `json:"allow_untrusted_tls"`
	SettleSeconds     int    `json:"settle_seconds,omitempty"`
}

type siteSetup struct {
	input *bufio.Reader
	fd    int
	err   error
}

func promptForSite(input *bufio.Reader, options executionOptions, operator string) (siteConfig, error) {
	fd := int(os.Stdin.Fd())
	if !term.IsTerminal(fd) {
		return siteConfig{}, consoleError("터미널에서 설정을 실행하세요", "Run the setup in a terminal.")
	}
	fmt.Println(consoleText("ABLESTACK 현장 설정", "ABLESTACK site setup"))
	wizard := siteSetup{input: input, fd: fd}
	config := wizard.collect(options, operator)
	return config, wizard.err
}

func (w *siteSetup) collect(options executionOptions, operator string) siteConfig {
	modes := map[string]string{"1": "hci", "2": "vm", "3": "standalone"}
	mode := modes[w.ask(consoleText("구성 유형 (1 HCI / 2 VM / 3 Standalone)", "Deployment type (1 HCI / 2 VM / 3 Standalone)"), "", consoleText("1, 2, 3 중 하나를 입력하세요.", "Enter 1, 2, or 3."), func(value string) bool {
		return modes[value] != ""
	})]
	version := w.ask(consoleText("ABLESTACK 버전 (1 Europa / 2 Diplo)", "ABLESTACK version (1 Europa / 2 Diplo)"),
		"", consoleText("1 또는 2를 입력하세요.", "Enter 1 or 2."), func(value string) bool {
			return value == "1" || value == "2"
		})
	cubePort, gluePort, moldPort, wallPort := 19090, 18443, 18443, 18081
	if version == "2" {
		cubePort, gluePort, moldPort, wallPort = 9090, 8443, 8080, 8081
	}
	if runtime.GOOS != "linux" {
		if options.NetworkMode == "" {
			options.NetworkMode = w.networkMode(defaultNetworkMode())
		}
		if options.WindowsVersion == "" {
			options.WindowsVersion = w.windowsVersion("auto")
		}
		if options.Browser == "" {
			choices := map[string]string{"1": "chrome", "2": "edge", "3": "auto"}
			options.Browser = choices[w.ask(consoleText("캡처 브라우저 (1 Chrome / 2 Edge / 3 자동)", "Capture browser (1 Chrome / 2 Edge / 3 Auto)"), "3", consoleText("1, 2, 3 중 하나를 입력하세요.", "Enter 1, 2, or 3."), func(value string) bool {
				return choices[value] != ""
			})]
		}
	}
	minHosts := 1
	if mode == "hci" {
		minHosts = 0
	}
	project := w.ask(consoleText("작업명", "Project name"), "ABLESTACK", consoleText("작업명을 50자 이하로 입력하세요.", "Enter a project name of up to 50 characters."), textWithin(50))
	if operator == "" {
		operator = w.ask(consoleText("작업자", "Operator"), "", consoleText("작업자를 50자 이하로 입력하세요.", "Enter an operator name of up to 50 characters."), textWithin(50))
	}
	config := siteConfig{
		executionOptions: options,
		Project:          project,
		Operator:         operator,
		DeploymentType:   mode,
		CaptureDetails:   true,
		Accounts:         make(map[string]siteAccount),
		Hosts:            make([]siteTarget, 0),
		Services:         make(map[string]siteTarget),
	}
	hostCount := w.number(consoleText("호스트 수", "Number of hosts"), "", minHosts, 0)
	allowUntrusted := w.yes(consoleText("현장 장비의 신뢰되지 않는 HTTPS 인증서도 허용할까요?", "Allow untrusted HTTPS certificates from site equipment?"), true)
	shared := hostCount > 1 && w.yes(consoleText("Cube 호스트에 같은 계정을 사용할까요?", "Use the same account for all Cube hosts?"), true)
	if shared {
		config.Accounts["cockpit"] = w.account(consoleText("Cube 공통", "Shared Cube account"))
	}
	names := make(map[string]bool)
	for index := 1; index <= hostCount && w.err == nil; index++ {
		name := w.ask(fmt.Sprintf(consoleText("Cube %d 이름", "Cube %d name"), index), fmt.Sprintf("ablecube%d", index),
			consoleText("이름은 42자 이하로 입력하고 다른 Cube 이름과 겹치지 않게 하세요.", "Enter a unique Cube name of up to 42 characters."), func(value string) bool {
				return textWithin(42)(value) && !names[value]
			})
		names[name] = true
		host := w.target(name, cubePort, allowUntrusted)
		host.Account = "cockpit"
		if !shared {
			if hostCount > 1 {
				host.Account = fmt.Sprintf("cockpit_%d", index)
			}
			config.Accounts[host.Account] = w.account(name)
		}
		config.Hosts = append(config.Hosts, host)
	}
	if len(config.Hosts) > 0 && w.err == nil {
		index := 1
		if len(config.Hosts) > 1 {
			fmt.Println(consoleText("CCVM에 접속할 마스터 호스트를 선택하세요.", "Choose the master host for the CCVM connection."))
			for i, host := range config.Hosts {
				fmt.Printf("  %d  %s\n", i+1, host.Name)
			}
			index = w.number(consoleText("마스터 호스트 번호", "Master host number"), "1", 1, len(config.Hosts))
		}
		if index > 0 {
			config.MasterHost = config.Hosts[index-1].Name
		}
	}

	if mode == "hci" {
		config.Services["glue"], config.Accounts["glue"] = w.service("glue", "Glue", gluePort, allowUntrusted)
	}
	moldScheme := "https"
	if version == "2" {
		moldScheme = w.ask(consoleText("Mold 접속 방식 (http / https)", "Mold protocol (http / https)"),
			"http", consoleText("http 또는 https를 입력하세요.", "Enter http or https."), func(value string) bool {
				return strings.EqualFold(value, "http") || strings.EqualFold(value, "https")
			})
	}
	mold := w.target("Mold", moldPort, allowUntrusted)
	mold.Account, mold.Scheme = "mold", strings.ToLower(moldScheme)
	config.Services["mold"], config.Accounts["mold"] = mold, w.account("Mold")
	config.Services["wall"] = siteTarget{
		Name: "Wall", Port: w.port("Wall", wallPort), Account: "wall",
		AllowUntrustedTLS: allowUntrusted, SettleSeconds: 4,
	}
	config.Accounts["wall"] = w.account("Wall")
	return config
}

func (w *siteSetup) networkMode(current string) string {
	if w.yes(consoleText("폐쇄망에서 실행할까요?", "Run in offline mode?"), current == "offline") {
		return "offline"
	}
	return "online"
}

func (w *siteSetup) windowsVersion(current string) string {
	return w.ask(consoleText("Windows 버전 (auto 자동 감지 / 10 / 11)", "Windows version (auto detect / 10 / 11)"), current, consoleText("auto, 10, 11 중 하나를 입력하세요.", "Enter auto, 10, or 11."), validWindowsVersion)
}

func (w *siteSetup) ask(prompt, defaultValue, invalid string, valid func(string) bool) string {
	if defaultValue != "" {
		prompt += " [" + defaultValue + "]"
	}
	for w.err == nil {
		fmt.Print(prompt + " > ")
		line, err := w.input.ReadString('\n')
		if err != nil {
			w.err = fmt.Errorf(consoleText("설정 입력이 중단되었습니다: %w", "Setup input was interrupted: %w"), err)
			break
		}
		value := strings.TrimSpace(line)
		if value == "" {
			value = defaultValue
		}
		if valid(value) {
			return value
		}
		fmt.Println(invalid)
	}
	return ""
}

func (w *siteSetup) number(prompt, fallback string, minimum, maximum int) int {
	message := fmt.Sprintf(consoleText("%d 이상의 숫자를 입력하세요.", "Enter a number of at least %d."), minimum)
	if maximum > 0 {
		message = fmt.Sprintf(consoleText("%d부터 %d 사이의 숫자를 입력하세요.", "Enter a number between %d and %d."), minimum, maximum)
	}
	value := w.ask(prompt, fallback, message, func(value string) bool {
		count, err := strconv.Atoi(value)
		return err == nil && count >= minimum && (maximum == 0 || count <= maximum)
	})
	number, _ := strconv.Atoi(value)
	return number
}

func (w *siteSetup) yes(prompt string, defaultYes bool) bool {
	fallback := "n"
	if defaultYes {
		fallback = "y"
	}
	answer := w.ask(prompt+" (y/n)", fallback, consoleText("y 또는 n을 입력하세요.", "Enter y or n."), func(value string) bool {
		return strings.EqualFold(value, "y") || strings.EqualFold(value, "n")
	})
	return strings.EqualFold(answer, "y")
}

func (w *siteSetup) account(label string) siteAccount {
	username := w.ask(label+consoleText(" 아이디", " username"), "", consoleText("아이디를 입력하세요.", "Enter a username."), textWithin(0))
	for w.err == nil {
		fmt.Print(label + consoleText(" 비밀번호 (화면에 표시되지 않음) > ", " password (hidden) > "))
		password, err := term.ReadPassword(w.fd)
		fmt.Println()
		if err != nil {
			w.err = fmt.Errorf(consoleText("비밀번호 입력이 중단되었습니다: %w", "Password entry was interrupted: %w"), err)
			break
		}
		if len(password) > 0 && string(password) != "CHANGE_ME" && utf8.Valid(password) {
			return siteAccount{Username: username, Password: string(password)}
		}
		fmt.Println(consoleText("실제 비밀번호를 입력하세요.", "Enter the actual password."))
	}
	return siteAccount{Username: username}
}

func (w *siteSetup) port(name string, defaultPort int) int {
	return w.number(name+consoleText(" 포트", " port"), strconv.Itoa(defaultPort), 1, 65535)
}

func (w *siteSetup) target(name string, defaultPort int, allowUntrusted bool) siteTarget {
	address := w.ask(name+" IP", "", consoleText("IPv4 또는 IPv6 주소를 입력하세요.", "Enter an IPv4 or IPv6 address."), func(value string) bool {
		ip, err := netip.ParseAddr(value)
		return err == nil && ip.Zone() == ""
	})
	target := siteTarget{Name: name, AllowUntrustedTLS: allowUntrusted}
	if w.err == nil {
		ip, _ := netip.ParseAddr(address)
		target.IP = ip.String()
		target.Port = w.port(name, defaultPort)
	}
	return target
}

func (w *siteSetup) service(key, name string, defaultPort int, allowUntrusted bool) (siteTarget, siteAccount) {
	target := w.target(name, defaultPort, allowUntrusted)
	target.Account = key
	return target, w.account(name)
}

func textWithin(limit int) func(string) bool {
	return func(value string) bool {
		return value != "" && utf8.ValidString(value) && strings.IndexFunc(value, unicode.IsControl) < 0 &&
			(limit == 0 || utf8.RuneCountInString(value) <= limit)
	}
}

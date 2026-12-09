package main

import (
	"bufio"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
)

func runLinux(input *bufio.Reader) (int, error) {
	executable, err := os.Executable()
	if err != nil {
		return 2, err
	}
	args := os.Args[1:]
	var session []byte
	if len(args) == 0 {
		site, err := promptForSite(input, executionOptions{}, "")
		if err != nil {
			return 2, err
		}
		session, err = json.Marshal(site)
		if err != nil {
			return 2, err
		}
		defer clear(session)
		args = []string{"-"}
	}
	script := filepath.Join(filepath.Dir(executable), "capture_report.py")
	command := exec.Command("/usr/bin/python3", append([]string{"-X", "utf8", "-B", script}, args...)...)
	return runCaptureCommand(command, session)
}

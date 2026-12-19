//go:build windows

package server

import (
	"os/exec"
	"syscall"
)

// hiddenWindowAttr 让被拉起的控制台子进程（server_winsvc.exe）不弹黑窗。
func hiddenWindowAttr() *syscall.SysProcAttr {
	return &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
}

// childProcAttr 用于 C2 / DSH 内核等子进程（当前与 hiddenWindowAttr 相同；
// 环境变量剥离在 launchEnv 里做，保持跨平台）。
func childProcAttr() *syscall.SysProcAttr { return hiddenWindowAttr() }

// terminateChildProcess Windows 上直接结束子进程。
func terminateChildProcess(cmd *exec.Cmd, _ int) {
	if cmd != nil && cmd.Process != nil {
		_ = cmd.Process.Kill()
	}
}

// signalProcessAlive Windows 上 os.FindProcess 对任意 pid 都成功，无法可靠判活；
// 仍返回 true 以保持既有语义（由端口探测兜底）。
func signalProcessAlive(_ int) bool { return true }

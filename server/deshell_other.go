//go:build !windows

package server

import (
	"os"
	"os/exec"
	"syscall"
)

func hiddenWindowAttr() *syscall.SysProcAttr { return nil }

// childProcAttr 为 C2/DSH 子进程建立独立进程组：便于整体终止，也避免终端 Ctrl+C
// 连带把后台子进程一起杀掉。
func childProcAttr() *syscall.SysProcAttr { return &syscall.SysProcAttr{Setpgid: true} }

// terminateChildProcess 结束子进程及其进程组，防止派生子进程成为孤儿残留。
func terminateChildProcess(cmd *exec.Cmd, pid int) {
	if pid <= 0 {
		return
	}
	if err := syscall.Kill(-pid, syscall.SIGKILL); err != nil {
		if cmd != nil && cmd.Process != nil {
			_ = cmd.Process.Kill()
		} else if p, e := os.FindProcess(pid); e == nil {
			_ = p.Kill()
		}
	}
}

// signalProcessAlive 用信号 0 判断 Unix 进程是否仍存活。
func signalProcessAlive(pid int) bool {
	if pid <= 0 {
		return false
	}
	err := syscall.Kill(pid, 0)
	return err == nil || err == syscall.EPERM
}

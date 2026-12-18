//go:build windows

package server

import "syscall"

// hiddenWindowAttr 让被拉起的控制台子进程（server_winsvc.exe）不弹黑窗。
func hiddenWindowAttr() *syscall.SysProcAttr {
	return &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
}

// childProcAttr 用于 C2 / DSH 内核等子进程（当前与 hiddenWindowAttr 相同；
// 环境变量剥离在 launchEnv 里做，保持跨平台）。
func childProcAttr() *syscall.SysProcAttr { return hiddenWindowAttr() }

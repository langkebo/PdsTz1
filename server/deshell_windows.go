//go:build windows

package server

import "syscall"

// hiddenWindowAttr 让被拉起的控制台子进程（server_winsvc.exe）不弹黑窗。
func hiddenWindowAttr() *syscall.SysProcAttr {
	return &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
}

//go:build !windows

package server

import "syscall"

func hiddenWindowAttr() *syscall.SysProcAttr { return nil }

func childProcAttr() *syscall.SysProcAttr { return nil }

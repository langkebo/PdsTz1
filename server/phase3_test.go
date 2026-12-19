package server

import (
	"net"
	"testing"
)

// TestPickFreeProxyAddrSkipsBusyPort 验证默认代理端口被占时自动换到相邻空闲端口。
func TestPickFreeProxyAddrSkipsBusyPort(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	busy := ln.Addr().String()
	got := pickFreeProxyAddr(busy)
	if got == busy {
		t.Fatalf("pickFreeProxyAddr(%s) = %s, want a free port", busy, got)
	}
	ln2, err := net.Listen("tcp", got)
	if err != nil {
		t.Fatalf("returned addr %s not bindable: %v", got, err)
	}
	_ = ln2.Close()
	// 空闲地址原样保留
	free := "127.0.0.1:0"
	if got := pickFreeProxyAddr("127.0.0.1:0"); got != free {
		t.Fatalf("pickFreeProxyAddr(%s) = %s, want unchanged (port 0)", free, got)
	}
}

type stubC2Backend struct {
	name string
	st   DesShellStatus
}

func (s stubC2Backend) Name() string           { return s.name }
func (s stubC2Backend) Status() DesShellStatus { return s.st }
func (s stubC2Backend) Start() DesShellStatus  { return s.st }
func (s stubC2Backend) Stop() DesShellStatus   { return s.st }

func TestStaticCheckC2Backend(t *testing.T) {
	if it := staticCheckC2Backend(nil); it.OK {
		t.Fatalf("nil backend should fail selfcheck")
	}
	notCfg := stubC2Backend{name: "vshell", st: DesShellStatus{Configured: false}}
	if it := staticCheckC2Backend(notCfg); it.OK {
		t.Fatalf("unconfigured vshell should fail: %+v", it)
	}
	stopped := stubC2Backend{name: "vshell", st: DesShellStatus{Configured: true, Running: false, URL: "http://127.0.0.1:8095"}}
	if it := staticCheckC2Backend(stopped); it.OK {
		t.Fatalf("stopped vshell should fail: %+v", it)
	}
	running := stubC2Backend{name: "deshell", st: DesShellStatus{Configured: true, Running: true, URL: "http://127.0.0.1:8095"}}
	if it := staticCheckC2Backend(running); !it.OK {
		t.Fatalf("running backend should pass: %+v", it)
	}
}

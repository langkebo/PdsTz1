package server

import (
	"log"
	"net"
	"strconv"
)

// pickFreeProxyAddr 返回可绑定的流量录制代理监听地址。
//
// 默认 127.0.0.1:8788 在 Windows 上可用；但 Kali 预装的 pojun 会占 8788
// （docs/跨平台兼容与C2替换方案-2026-12-19.md Phase 0/3 实测），导致
// [traffic] proxy stopped: bind: address already in use。这里在 addr 被占用时
// 沿同 host 向后找最多 20 个空闲端口（8789..），避免录制代理整体失效。
func pickFreeProxyAddr(addr string) string {
	host, portStr, err := net.SplitHostPort(addr)
	if err != nil {
		return addr
	}
	port, err := strconv.Atoi(portStr)
	if err != nil || port <= 0 || port >= 65536 {
		return addr
	}
	for i := 0; i < 20; i++ {
		p := port + i
		if p >= 65536 {
			break
		}
		cand := net.JoinHostPort(host, strconv.Itoa(p))
		ln, lerr := net.Listen("tcp", cand)
		if lerr != nil {
			continue
		}
		_ = ln.Close()
		if i > 0 {
			log.Printf("[traffic] %s 被占用，录制代理改用 %s", addr, cand)
		}
		return cand
	}
	return addr
}

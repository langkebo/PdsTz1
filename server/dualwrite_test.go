package server

import (
	"context"
	"testing"
	"time"
)

func TestDualWriteTokenRenewInterval(t *testing.T) {
	if dualWriteTokenRenewInterval <= 0 {
		t.Fatalf("续期间隔必须为正: %v", dualWriteTokenRenewInterval)
	}
	if dualWriteTokenRenewInterval >= serviceTokenTTL {
		t.Fatalf("续期间隔 %v 必须小于 token TTL %v", dualWriteTokenRenewInterval, serviceTokenTTL)
	}
	if want := serviceTokenTTL / 2; dualWriteTokenRenewInterval != want {
		t.Fatalf("续期间隔 = %v, 期望 TTL/2 = %v", dualWriteTokenRenewInterval, want)
	}
}

func TestDualWriteTokenRenewerNoKey(t *testing.T) {
	s := &Server{ctx: context.Background()}
	done := make(chan struct{})
	go func() {
		s.runDualWriteTokenRenewer(context.Background(), 10*time.Millisecond)
		close(done)
	}()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("无 jwtKey 时续期器应立即返回")
	}
}

func TestDualWriteTokenRenewerStopsOnCancel(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	s := &Server{ctx: ctx, jwtKey: []byte("test-only-key")}
	done := make(chan struct{})
	go func() {
		// 间隔足够长，不触发 syncDualWriteConfig（避免单测依赖外部 DB）
		s.runDualWriteTokenRenewer(ctx, time.Hour)
		close(done)
	}()
	cancel()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("ctx 取消后续期器应退出")
	}
}

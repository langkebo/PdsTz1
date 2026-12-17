"use client";

import * as React from "react";

import { BotMessageSquareIcon, ExternalLinkIcon, Loader2Icon, PlayIcon, RefreshCwIcon, SquareIcon, WifiOffIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { DSHStatus } from "@/lib/types";

// 参考原项目 legacy-frontend/dsh-bridge.js 的行为：
//   1) 读后端桥文件/接口拿「带 token 的 DSH 地址」（这里走 GET /api/dsh/port，
//      等价于 dsh-bridge.js 读 /static/dsh-port.json）；
//   2) 给 iframe 拼上 interactions=answer（否则 api-gateway 不启动事件泵 → 空白）
//      与当前主题 theme=light|dark（随 PdsTz 主题切换同步）；
//   3) 每 8s 探测一次（对齐 dsh-bridge.js 的 probeLoop 间隔），掉线回退到引导页。
const POLL_MS = 8000;

function withQuery(base: string, key: string, value: string): string {
  if (!base) return base;
  const re = new RegExp(`([?&])${key}=[^&]*`);
  if (re.test(base)) return base.replace(re, `$1${key}=${value}`);
  return base + (base.includes("?") ? "&" : "?") + `${key}=${value}`;
}

function buildFrameSrc(url: string, theme: "light" | "dark"): string {
  if (!url) return "";
  let src = withQuery(url, "interactions", "answer");
  src = withQuery(src, "theme", theme);
  return src;
}

export default function DSHPage() {
  const { ui } = useUITranslation();
  const [status, setStatus] = React.useState<DSHStatus | null>(null);
  const [frameUrl, setFrameUrl] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [starting, setStarting] = React.useState(false);
  const [error, setError] = React.useState("");
  const [errorKind, setErrorKind] = React.useState<"status" | "start">("status");
  const [frameLoaded, setFrameLoaded] = React.useState(false);
  // 未连通提示条：端口可达但 iframe 迟迟不 onLoad（原项目截图右下角「DSH 未连通」）。
  const [frameSlow, setFrameSlow] = React.useState(false);
  const [theme, setTheme] = React.useState<"light" | "dark">("light");
  const themeRef = React.useRef<"light" | "dark">("light");
  const iframeRef = React.useRef<HTMLIFrameElement | null>(null);

  // 跟随 PdsTz 的主题（dsh-bridge.js 的 withThemeParam 逻辑）。
  React.useEffect(() => {
    const read = () => (document.documentElement.classList.contains("dark") ? "dark" : "light") as "light" | "dark";
    const next = read();
    themeRef.current = next;
    setTheme(next);
    const obs = new MutationObserver(() => {
      const t = read();
      if (t !== themeRef.current) {
        themeRef.current = t;
        setTheme(t);
      }
    });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => obs.disconnect();
  }, []);

  const refresh = React.useCallback(async () => {
    try {
      const st = await api.dshStatus();
      setStatus(st);
      setError("");
      if (st.running) {
        const port = await api.dshPort().catch(() => null);
        const url = port?.url || st.url || "";
        if (url) {
          setFrameUrl(url);
        } else {
          // 运行中但还没拿到带 token 的地址（桥文件尚未写）：保留引导态并显示刷新入口
          setFrameUrl("");
        }
      } else {
        setFrameUrl("");
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void refresh();
    const timer = setInterval(() => {
      void refresh();
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  // iframe 地址变化时回到加载态（dsh-loader.gif 遮罩，直到 onLoad）
  React.useEffect(() => {
    setFrameLoaded(false);
    setFrameSlow(false);
  }, [frameUrl]);

  // 未连通提示条：running 状态下 15s 内 iframe 仍未 onLoad 才提示，避免加载慢误报。
  const runningNow = Boolean(status?.running) && Boolean(frameUrl);
  React.useEffect(() => {
    if (!runningNow || frameLoaded) {
      setFrameSlow(false);
      return;
    }
    const timer = setTimeout(() => setFrameSlow(true), 15000);
    return () => clearTimeout(timer);
  }, [runningNow, frameLoaded, frameUrl]);

  async function handleStart() {
    setStarting(true);
    setError("");
    try {
      const st = await api.dshStart();
      setStatus(st);
      if (st.error) {
        setErrorKind("start");
        setError(st.error);
      }
      // start() 返回时端口可能还没就绪（后端异步等 30s），轮询刷新几次直到 running。
      for (let i = 0; i < 10; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        const next = await api.dshStatus();
        setStatus(next);
        if (next.running) {
          const port = await api.dshPort().catch(() => null);
          if (port?.url) setFrameUrl(port.url);
          break;
        }
        if (next.error) {
          setErrorKind("start");
          setError(next.error);
          break;
        }
      }
    } catch (e) {
      setErrorKind("start");
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  async function handleStop() {
    try {
      const st = await api.dshStop();
      setStatus(st);
      setFrameUrl("");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const running = Boolean(status?.running) && Boolean(frameUrl);
  const configured = Boolean(status?.configured);

  function statusBadge() {
    if (loading) return { text: ui("dsh.checking"), cls: "bg-muted text-muted-foreground" };
    if (!configured) return { text: ui("dsh.notConfigured"), cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400" };
    if (status?.running) return { text: ui("dsh.running"), cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400" };
    return { text: ui("dsh.notStarted"), cls: "bg-slate-500/15 text-slate-600 dark:text-slate-300" };
  }
  const badge = statusBadge();

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <BotMessageSquareIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("dsh.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("dsh.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${badge.cls}`}>
            <span className="size-1.5 rounded-full bg-current" />
            {badge.text}
          </span>
          {running && status?.port ? (
            <span className="text-muted-foreground text-xs tabular-nums">
              {ui("dsh.port")} {status.port}
            </span>
          ) : null}
          {running && status?.pid ? (
            <span className="text-muted-foreground text-xs tabular-nums">
              {ui("dsh.pid")} {status.pid}
            </span>
          ) : null}
          {running ? (
            <>
              <Button size="sm" variant="outline" onClick={() => void refresh()}>
                <RefreshCwIcon />
                {ui("dsh.refreshStatus")}
              </Button>
              <Button size="sm" variant="outline" onClick={() => iframeRef.current?.contentWindow?.location.reload()}>
                <RefreshCwIcon />
                {ui("dsh.reload")}
              </Button>
              <Button size="sm" variant="outline" asChild>
                <a href={frameUrl} target="_blank" rel="noopener noreferrer">
                  <ExternalLinkIcon />
                  {ui("dsh.openNewWindow")}
                </a>
              </Button>
              <Button size="sm" variant="destructive" onClick={() => void handleStop()}>
                <SquareIcon />
                {ui("dsh.stop")}
              </Button>
            </>
          ) : (
            <Button size="sm" variant="outline" onClick={() => void refresh()}>
              <RefreshCwIcon />
              {ui("dsh.retry")}
            </Button>
          )}
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {errorKind === "start" ? ui("dsh.startFailed", { error }) : ui("dsh.statusFailed", { error })}
        </div>
      ) : null}

      {/* Body */}
      {running ? (
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border bg-background">
          <iframe
            ref={iframeRef}
            title={ui("dsh.frameTitle")}
            src={buildFrameSrc(frameUrl, theme)}
            className="min-h-[60vh] w-full flex-1 border-0"
            allow="clipboard-read; clipboard-write"
            onLoad={() => setFrameLoaded(true)}
          />
          {!frameLoaded ? (
            <div className="bg-background/90 pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={theme === "dark" ? "/dsh-loader-dark.gif" : "/dsh-loader.gif"}
                alt=""
                className="size-24"
              />
              <span className="text-muted-foreground text-xs">{ui("dsh.loadingFrame")}</span>
            </div>
          ) : null}
          {frameSlow ? (
            <div className="pointer-events-auto absolute right-3 bottom-9 z-10 flex items-center gap-2 rounded-lg border border-destructive/40 bg-background/95 px-3 py-2 text-xs shadow-lg">
              <WifiOffIcon className="size-4 shrink-0 text-destructive" />
              <span className="font-medium text-destructive">{ui("dsh.disconnected")}</span>
              <span className="text-muted-foreground max-w-[320px]">
                {ui("dsh.disconnectedHint", { seconds: 15 })}
              </span>
              <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" onClick={() => iframeRef.current?.contentWindow?.location.reload()}>
                {ui("dsh.disconnectedReload")}
              </Button>
              <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" asChild>
                <a href={frameUrl} target="_blank" rel="noopener noreferrer">
                  {ui("dsh.disconnectedOpen")}
                </a>
              </Button>
            </div>
          ) : null}
          <p className="text-muted-foreground border-t px-3 py-1.5 text-[11px]">{ui("dsh.iframeHint")}</p>
        </div>
      ) : (
        <div className="flex flex-1 items-center justify-center">
          <Card className="w-full max-w-lg">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <BotMessageSquareIcon className="size-4" />
                {ui("dsh.title")}
              </CardTitle>
              <CardDescription>
                {loading
                  ? ui("dsh.checking")
                  : !configured
                    ? ui("dsh.notConfiguredHint")
                    : status?.running
                      ? ui("dsh.iframeHint")
                      : ui("dsh.notStartedHint")}
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {status && (status.home || status.port || status.exe) ? (
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                  {status.port ? (
                    <>
                      <dt className="text-muted-foreground">{ui("dsh.port")}</dt>
                      <dd className="truncate tabular-nums">{status.port}</dd>
                    </>
                  ) : null}
                  {status.home ? (
                    <>
                      <dt className="text-muted-foreground">{ui("dsh.home")}</dt>
                      <dd className="truncate font-mono">{status.home}</dd>
                    </>
                  ) : null}
                  {status.exe ? (
                    <>
                      <dt className="text-muted-foreground">{ui("dsh.exe")}</dt>
                      <dd className="truncate font-mono">{status.exe}</dd>
                    </>
                  ) : null}
                </dl>
              ) : null}
              <div className="flex gap-2">
                {configured && !status?.running ? (
                  <Button onClick={() => void handleStart()} disabled={starting}>
                    {starting ? <Loader2Icon className="animate-spin" /> : <PlayIcon />}
                    {starting ? ui("dsh.starting") : ui("dsh.start")}
                  </Button>
                ) : null}
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}

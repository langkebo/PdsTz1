"use client";

// DesShell C2 控制台页（对照原项目截图 cf75188c，行为照原项目 legacy-frontend/deshell-bridge.js）：
//   1) 直连 http://127.0.0.1:8095（原项目实测 DRT 的 /deshell 反代会被 SPA catch-all 吞掉）；
//   2) 免登录必须走 hash 路由的 path 参数 `#/loginSSO/<token>`（用 ?token= 会静默停在登录页）；
//   3) token 与 server_winsvc.exe 启动参数 `-t` 一致（后端 /api/deshell/port 给出）；
//   4) 主题通过 iframe URL 的 `&theme=` 传入（deshell-bridge.js 夜间模式同步逻辑）；
//   5) 未启动（端口不在听）时展示引导：显示运行目录/端口，可一键拉起或手动启动。
// 后端接口：GET /api/deshell/status、GET /api/deshell/port、POST /api/deshell/{start,stop}。

import * as React from "react";

import {
  ExternalLinkIcon,
  Loader2Icon,
  PlayIcon,
  RadioTowerIcon,
  RefreshCwIcon,
  SquareIcon,
  TerminalSquareIcon,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { DesShellStatus } from "@/lib/types";

const POLL_MS = 8000;

// 主题同步：DesShell 是独立 SPA，读自己 index.html 引导脚本的 `?theme=`；
// 追加时注意 URL 已有 `#/loginSSO/...`，query 必须拼在 `#` 之前（否则 hash 路由被截断）。
function withThemeParam(url: string, theme: "light" | "dark"): string {
  if (!url) return url;
  const hashIdx = url.indexOf("#");
  const base = hashIdx >= 0 ? url.slice(0, hashIdx) : url;
  const hash = hashIdx >= 0 ? url.slice(hashIdx) : "";
  const sep = base.includes("?") ? "&" : "?";
  return `${base}${sep}theme=${theme}${hash}`;
}

export default function DesShellPage() {
  const { ui } = useUITranslation();
  const [status, setStatus] = React.useState<DesShellStatus | null>(null);
  const [ssoUrl, setSsoUrl] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [starting, setStarting] = React.useState(false);
  const [stopping, setStopping] = React.useState(false);
  const [error, setError] = React.useState("");
  const [frameLoaded, setFrameLoaded] = React.useState(false);
  const [theme, setTheme] = React.useState<"light" | "dark">("light");
  const themeRef = React.useRef<"light" | "dark">("light");
  const iframeRef = React.useRef<HTMLIFrameElement | null>(null);

  // 跟随 PdsTz 主题（drt-embed-theme.js / deshell-bridge.js 夜间模式同步）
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
      const st = await api.deshellStatus();
      setStatus(st);
      setError("");
      if (st.running) {
        const p = await api.deshellPort().catch(() => null);
        const next = p?.sso_url || st.sso_url || "";
        // 幂等：地址没变就不动 iframe，避免重载丢掉控制台现场（deshell-bridge.js applyDeshellFrame）
        setSsoUrl((cur) => (cur === next ? cur : next));
      } else {
        setSsoUrl("");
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

  React.useEffect(() => {
    setFrameLoaded(false);
  }, [ssoUrl]);

  async function handleStart() {
    setStarting(true);
    setError("");
    try {
      const st = await api.deshellStart();
      setStatus(st);
      if (st.error) setError(st.error);
      for (let i = 0; i < 10; i++) {
        await new Promise((r) => setTimeout(r, 1200));
        const next = await api.deshellStatus();
        setStatus(next);
        if (next.running) {
          const p = await api.deshellPort().catch(() => null);
          if (p?.sso_url) setSsoUrl(p.sso_url);
          break;
        }
        if (next.error) {
          setError(next.error);
          break;
        }
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  async function handleStop() {
    setStopping(true);
    try {
      const st = await api.deshellStop();
      setStatus(st);
      setSsoUrl("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStopping(false);
    }
  }

  const running = Boolean(status?.running);
  const frameSrc = React.useMemo(() => withThemeParam(ssoUrl, theme), [ssoUrl, theme]);

  function statusBadge() {
    if (loading) return { text: ui("deshell.checking"), cls: "bg-muted text-muted-foreground" };
    if (!status?.configured && !status?.running) {
      return { text: ui("deshell.notInstalled"), cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400" };
    }
    if (running) return { text: ui("deshell.running"), cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400" };
    return { text: ui("deshell.notStarted"), cls: "bg-slate-500/15 text-slate-600 dark:text-slate-300" };
  }
  const badge = statusBadge();

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <RadioTowerIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("deshell.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("deshell.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${badge.cls}`}>
            <span className="size-1.5 rounded-full bg-current" />
            {badge.text}
          </span>
          {status?.port ? (
            <span className="text-muted-foreground text-xs tabular-nums">
              {ui("deshell.port")} {status.port}
            </span>
          ) : null}
          {running ? (
            <>
              <Button size="sm" variant="outline" onClick={() => void refresh()}>
                <RefreshCwIcon />
                {ui("deshell.refreshStatus")}
              </Button>
              <Button size="sm" variant="outline" onClick={() => iframeRef.current?.contentWindow?.location.reload()}>
                <RefreshCwIcon />
                {ui("deshell.reload")}
              </Button>
              <Button size="sm" variant="outline" asChild>
                <a href={frameSrc} target="_blank" rel="noopener noreferrer">
                  <ExternalLinkIcon />
                  {ui("deshell.openNewWindow")}
                </a>
              </Button>
              <Button size="sm" variant="destructive" onClick={() => void handleStop()} disabled={stopping}>
                <SquareIcon />
                {ui("deshell.stop")}
              </Button>
            </>
          ) : (
            <Button size="sm" variant="outline" onClick={() => void refresh()}>
              <RefreshCwIcon />
              {ui("deshell.retry")}
            </Button>
          )}
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {ui("deshell.error", { error })}
        </div>
      ) : null}

      {/* Body */}
      {running && frameSrc ? (
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border bg-background">
          <iframe
            ref={iframeRef}
            title={ui("deshell.frameTitle")}
            src={frameSrc}
            className="min-h-[60vh] w-full flex-1 border-0"
            allow="clipboard-read; clipboard-write; fullscreen"
            onLoad={() => setFrameLoaded(true)}
          />
          {!frameLoaded ? (
            <div className="bg-background/90 pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={theme === "dark" ? "/dsh-loader-dark.gif" : "/dsh-loader.gif"} alt="" className="size-24" />
              <span className="text-muted-foreground text-xs">{ui("deshell.loadingFrame")}</span>
            </div>
          ) : null}
          <p className="text-muted-foreground border-t px-3 py-1.5 text-[11px]">{ui("deshell.iframeHint")}</p>
        </div>
      ) : (
        <div className="flex flex-1 items-center justify-center">
          <Card className="w-full max-w-lg">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <RadioTowerIcon className="size-4" />
                {ui("deshell.title")}
              </CardTitle>
              <CardDescription>
                {loading
                  ? ui("deshell.checking")
                  : !status?.configured
                    ? ui("deshell.notInstalledHint")
                    : ui("deshell.notStartedHint")}
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {status && (status.home || status.port || status.exe) ? (
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                  {status.port ? (
                    <>
                      <dt className="text-muted-foreground">{ui("deshell.port")}</dt>
                      <dd className="truncate tabular-nums">{status.port}</dd>
                    </>
                  ) : null}
                  {status.home ? (
                    <>
                      <dt className="text-muted-foreground">{ui("deshell.home")}</dt>
                      <dd className="truncate font-mono">{status.home}</dd>
                    </>
                  ) : null}
                  {status.exe ? (
                    <>
                      <dt className="text-muted-foreground">{ui("deshell.exe")}</dt>
                      <dd className="truncate font-mono">{status.exe}</dd>
                    </>
                  ) : null}
                </dl>
              ) : null}
              <div className="text-muted-foreground flex items-start gap-2 rounded-md border bg-muted/40 px-3 py-2 text-xs">
                <TerminalSquareIcon className="mt-0.5 size-3.5 shrink-0" />
                <span>{ui("deshell.manualHint")}</span>
              </div>
              <div className="flex gap-2">
                {status?.configured && !running ? (
                  <Button onClick={() => void handleStart()} disabled={starting}>
                    {starting ? <Loader2Icon className="animate-spin" /> : <PlayIcon />}
                    {starting ? ui("deshell.starting") : ui("deshell.start")}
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

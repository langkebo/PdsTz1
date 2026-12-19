#!/bin/sh
# egress-jail.sh — 代理池 L3 内核围栏（专用 uid + iptables owner）
#
# 契约：components/plugin-work/incoming/CONTRACT-proxy-pool-v1.md §一 L3 / §五 P7
#   "L3 内核：作业专用 uid + iptables owner：该 uid 只许到 127.0.0.1:19991"
#   "L3 是唯一的硬保证"；"L3 必须用专用 uid，不能按 root 限制"。
#
# 原理：OUTPUT 链按 `-m owner --uid-owner <JAIL_UID>` 匹配发包进程的 uid；
#   作业 uid 的流量只有两条放行：回环 + 到池引擎端口 19991，其余 REJECT。
#   因为规则是按出向 socket 的 uid 匹配，作业里任何写法（curl --noproxy '*'、
#   -x ''、裸 socket、脚本内部自己连）都出不了池子。这就是"硬保证"。
#
# 用法：
#   ./egress-jail.sh install        # 创建专用 uid + 装链 + OUTPUT 跳转（幂等）
#   ./egress-jail.sh uninstall      # 删除跳转 + 链（幂等；不动其它规则）
#   ./egress-jail.sh status         # 查看链与跳转
#   ./egress-jail.sh verify         # P7 验收（需 install 后）
#   环境：JAIL_UID 默认 65001；POOL_PORT 默认 19991；JAIL_UID_NAME 默认 pdstz-jail
#         （Windows 无 iptables → 本脚本拒绝执行，提示只在 Linux 用，符合已知边界）
#
# 注意：只把自己加的那一条 OUTPUT 跳转删掉；从不动别人/系统规则。
set -eu

JAIL_UID="${JAIL_UID:-65001}"
JAIL_UID_NAME="${JAIL_UID_NAME:-pdstz-jail}"
POOL_PORT="${POOL_PORT:-19991}"
CHAIN="PDSTZ_EGRESS_JAIL"
ACTION="${1:-status}"

die() { echo "[egress-jail] ERROR: $*" >&2; exit 1; }
say() { echo "[egress-jail] $*"; }

# ── 平台守卫：iptables owner 是 Linux 内核语义，Windows 明确不做 ──
if [ "$(uname -s 2>/dev/null || echo unknown)" != "Linux" ]; then
  die "L3 内核围栏只在 Linux 生效（当前 $(uname -s)）；Windows 上用不到 iptables，见 docs 已知边界"
fi
command -v iptables >/dev/null 2>&1 || die "iptables 未安装（需 root 与 netfilter owner 模块）"
[ "$(id -u)" = "0" ] || die "需要 root（iptables 改内核规则）"

# ── 专用 uid：存在就复用，不存在就建（nologin，不能当登录账号用）──
ensure_uid() {
  if id -u "$JAIL_UID_NAME" >/dev/null 2>&1; then
    EXIST_UID="$(id -u "$JAIL_UID_NAME")"
    [ "$EXIST_UID" = "$JAIL_UID" ] || die "用户 $JAIL_UID_NAME 已存在但 uid=$EXIST_UID ≠ $JAIL_UID（改 JAIL_UID 或换 JAIL_UID_NAME）"
  else
    useradd -r -u "$JAIL_UID" -s /usr/sbin/nologin -M -d /nonexistent -c "PdsTz proxy-pool egress jail (L3)" "$JAIL_UID_NAME" \
      || die "创建用户 $JAIL_UID_NAME (uid=$JAIL_UID) 失败"
    say "created user $JAIL_UID_NAME (uid=$JAIL_UID)"
  fi
}

# ── 链内规则（全量重建，幂等）──
build_chain() {
  iptables -N "$CHAIN" 2>/dev/null || iptables -F "$CHAIN"
  # 1) 只放行池引擎端口（显式 127.0.0.1:19991，契约红线）；
  #    不再放行整个 127.0.0.0/8，避免作业访问本机 8787/43110 等内网端口。
  iptables -A "$CHAIN" -d 127.0.0.1/32 -p tcp --dport "$POOL_PORT" -j ACCEPT
  # 2) 组播/ARP 类放行（内核邻居发现不走 owner 链，保留显式放行避免误伤）
  iptables -A "$CHAIN" -d 224.0.0.0/4 -j ACCEPT
  # 4) 其余一律 REJECT（不是 DROP：要在作业面拿到"网络层失败"的明确信号 ← P7）
  iptables -A "$CHAIN" -j REJECT --reject-with icmp-port-unreachable
}

# ── OUTPUT 跳转：只认"我们那一条"，幂等 ──
ensure_jump() {
  # 先删同名跳转（可能残留），再插最前面（排在其它 OUTPUT 规则之前才能兜住）
  while iptables -C OUTPUT -m owner --uid-owner "$JAIL_UID" -j "$CHAIN" 2>/dev/null; do
    iptables -D OUTPUT -m owner --uid-owner "$JAIL_UID" -j "$CHAIN"
  done
  iptables -I OUTPUT 1 -m owner --uid-owner "$JAIL_UID" -j "$CHAIN"
}

do_install() {
  ensure_uid
  build_chain
  ensure_jump
  say "installed: uid=$JAIL_UID($JAIL_UID_NAME) -> chain $CHAIN (only 127.0.0.1:$POOL_PORT + loopback)"
  iptables -S OUTPUT | grep -F "$CHAIN" || true
}

do_uninstall() {
  while iptables -C OUTPUT -m owner --uid-owner "$JAIL_UID" -j "$CHAIN" 2>/dev/null; do
    iptables -D OUTPUT -m owner --uid-owner "$JAIL_UID" -j "$CHAIN"
  done
  iptables -F "$CHAIN" 2>/dev/null || true
  iptables -X "$CHAIN" 2>/dev/null || true
  say "uninstalled (rule + chain removed; user $JAIL_UID_NAME kept)"
}

do_status() {
  echo "--- OUTPUT ---"
  iptables -S OUTPUT
  echo "--- $CHAIN ---"
  iptables -S "$CHAIN" 2>/dev/null || echo "(chain absent)"
  echo "--- uid ---"
  id "$JAIL_UID_NAME" 2>/dev/null || echo "(user $JAIL_UID_NAME absent)"
}

do_verify() {
  command -v curl >/dev/null 2>&1 || die "verify 需要 curl"
  echo "== P7-L3: 作业 uid($JAIL_UID) 下 curl --noproxy '*' 直连应网络层失败 =="
  # 1) 无代理直连外网：必须失败（connection refused / 网络不可达）
  set +e
  out="$(timeout 8 setpriv --reuid="$JAIL_UID" --regid="$JAIL_UID" --clear-groups \
        curl -sS --noproxy '*' -m 6 -o /dev/null -w '%{http_code}' https://ipinfo.io/ip 2>&1)"
  rc=$?
  set -e
  if [ "$rc" -ne 0 ]; then
    echo "  PASS 直连被内核拒绝 (rc=$rc): $(printf '%s' "$out" | head -1)"
  else
    die "FAIL 作业 uid 直连外网没被拦 (http=$out)——L3 未生效"
  fi
  # 2) 到池引擎端口必须放行（连接建立成功或引擎给业务回应都算通；超时/拒绝不算）
  #    注意：REJECT 与「引擎未起」都会得到 curl rc=7，必须结合规则命中/监听状态判断，
  #    不能再把 rc=7 直接当 PASS（假阳性）。
  rule_ok=0
  iptables -C "$CHAIN" -d 127.0.0.1/32 -p tcp --dport "$POOL_PORT" -j ACCEPT 2>/dev/null && rule_ok=1
  set +e
  out2="$(timeout 8 setpriv --reuid="$JAIL_UID" --regid="$JAIL_UID" --clear-groups \
         curl -sS --noproxy '*' -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:${POOL_PORT}/ctl/status" 2>&1)"
  rc2=$?
  set -e
  if [ "$rc2" -eq 0 ]; then
    if [ "$rule_ok" = "1" ]; then
      echo "  PASS 池端口放行 (http=$out2)"
    else
      die "FAIL 能连上池端口但放行规则缺失（规则被外部改动）"
    fi
  elif [ "$rc2" -eq 7 ]; then
    if [ "$rule_ok" = "1" ] && ! ss -ltn 2>/dev/null | grep -qE "[:.]${POOL_PORT}[[:space:]]"; then
      echo "  WARN 池引擎未监听 ${POOL_PORT}（放行规则在，但无法验证内核放行；请先启动 pool-engine 再 verify）"
    else
      die "FAIL 池端口被拦或服务异常 (rc=7, rule=$rule_ok): $(printf '%s' "$out2" | head -1)"
    fi
  else
    die "FAIL 池端口被拦 (rc=$rc2): $(printf '%s' "$out2" | head -1)"
  fi
  echo "== L3 verify done =="
}

case "$ACTION" in
  install)   do_install ;;
  uninstall) do_uninstall ;;
  status)    do_status ;;
  verify)    do_verify ;;
  *) echo "usage: $0 {install|uninstall|status|verify}" >&2; exit 2 ;;
esac

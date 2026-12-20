#!/bin/sh
# Close the host paths a sandbox container can use to reach PdsTz itself.
# The recording proxy already refuses loopback, metadata, postgres and the
# admin port. This script covers traffic that never enters the proxy:
#   - packets from the sandbox bridge to the host's published :18810
#   - packets routed from the sandbox bridge into the compose internal network
#     (postgres, docker-socket-proxy, the PdsTz container)
#   - packets toward the cloud metadata address
#
# Run on the Docker host after the networks exist. Safe to repeat.
# Pass --cleanup to remove PdsTz sandbox firewall and residual gateway rules
# (used on teardown or rollback).
set -eu

sandbox_net="${PdsTz_SANDBOX_NETWORK:-pdstz-sandbox}"
tun_dev="${PdsTz_GATEWAY_TUN:-pdstz-tun0}"
tun_table="${PdsTz_GATEWAY_ROUTE_TABLE:-218}"
tun_prio="${PdsTz_GATEWAY_RULE_PRIO:-218}"
sandbox_subnet="${PdsTz_SANDBOX_SUBNET:-}"
if [ -z "$sandbox_subnet" ] && command -v docker >/dev/null 2>&1; then
  # install.sh / update.sh may auto-pick a non-default subnet; read the real one from Docker.
  for s in $(docker network inspect "$sandbox_net" --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' 2>/dev/null || true); do
    case "$s" in *:*) ;; */*) sandbox_subnet="$s"; break ;; esac
  done
fi
sandbox_subnet="${sandbox_subnet:-172.30.0.0/16}"

if [ "${1:-}" = "--cleanup" ]; then
  # Best-effort removal of residual gateway chains, policy routing, and DOCKER-USER rules.
  sandbox_br=""
  if docker network inspect "$sandbox_net" >/dev/null 2>&1; then
    id=$(docker network inspect "$sandbox_net" --format '{{.Id}}')
    sandbox_br=$(printf 'br-%.12s\n' "$id")
  fi
  if command -v ip >/dev/null 2>&1; then
    if [ -n "$sandbox_br" ]; then
      ip rule del iif "$sandbox_br" lookup "$tun_table" priority "$tun_prio" 2>/dev/null || true
    fi
    ip rule del lookup "$tun_table" priority "$tun_prio" 2>/dev/null || true
    ip route flush table "$tun_table" 2>/dev/null || true
    ip link del "$tun_dev" 2>/dev/null || true
  fi
  if command -v iptables >/dev/null 2>&1; then
    iptables -t raw -D PREROUTING -i "$tun_dev" -d "$sandbox_subnet" -j ACCEPT 2>/dev/null || true
    iptables -t nat -D POSTROUTING -o "$tun_dev" -j ACCEPT 2>/dev/null || true
    if [ -n "$sandbox_br" ]; then
      iptables -t filter -D DOCKER-USER -i "$tun_dev" -o "$sandbox_br" -j ACCEPT 2>/dev/null || true
      iptables -t filter -D DOCKER-USER -i "$sandbox_br" -o "$tun_dev" -j ACCEPT 2>/dev/null || true
      iptables -t filter -D DOCKER-USER -i "$sandbox_br" ! -o "$sandbox_br" -j REJECT 2>/dev/null || true
      iptables -t filter -D DOCKER-USER -i "$sandbox_br" -d 169.254.169.254/32 -j REJECT 2>/dev/null || true
      iptables -t filter -D INPUT -i "$sandbox_br" -p tcp --dport 18810 -j REJECT 2>/dev/null || true
      iptables -t filter -D DOCKER-USER -i "$sandbox_br" -j PdsTz_GW_FWD 2>/dev/null || true
      iptables -t filter -D INPUT -i "$sandbox_br" -j PdsTz_GW_INPUT 2>/dev/null || true
      iptables -t nat -D PREROUTING -i "$sandbox_br" -j PdsTz_GW_NAT 2>/dev/null || true
      iptables -t mangle -D PREROUTING -i "$sandbox_br" -j PdsTz_GW_MANGLE 2>/dev/null || true
      for internal_net in $(docker network ls --format '{{.Name}}' 2>/dev/null | awk '$0 == "pdstz-internal" || $0 ~ /[_-]pdstz-internal$/ {print}'); do
        for cidr in $(docker network inspect "$internal_net" --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' 2>/dev/null || true); do
          case "$cidr" in *:*|"") continue ;; esac
          iptables -t filter -D DOCKER-USER -i "$sandbox_br" -d "$cidr" -p tcp --dport 18811 -j RETURN 2>/dev/null || true
          iptables -t filter -D DOCKER-USER -i "$sandbox_br" -d "$cidr" -j REJECT 2>/dev/null || true
        done
      done
    fi
    for pair in "filter:PdsTz_GW_FWD" "filter:PdsTz_GW_INPUT" "nat:PdsTz_GW_NAT" "mangle:PdsTz_GW_MANGLE"; do
      tbl="${pair%%:*}"
      ch="${pair##*:}"
      iptables -t "$tbl" -F "$ch" 2>/dev/null || true
      iptables -t "$tbl" -X "$ch" 2>/dev/null || true
    done
  fi
  echo "sandbox firewall & gateway rules cleaned up"
  exit 0
fi
bridge_for() {
  id=$(docker network inspect "$1" --format '{{.Id}}')
  printf 'br-%.12s\n' "$id"
}

ensure() {
  chain=$1
  shift
  if iptables -C "$chain" "$@" 2>/dev/null; then
    return 0
  fi
  iptables -I "$chain" "$@"
}

ensure_top() {
  chain=$1
  shift
  while iptables -C "$chain" "$@" 2>/dev/null; do
    iptables -D "$chain" "$@" 2>/dev/null || break
  done
  iptables -I "$chain" 1 "$@"
}

if ! docker network inspect "$sandbox_net" >/dev/null 2>&1; then
  echo "sandbox network $sandbox_net not found" >&2
  exit 1
fi

sandbox_br=$(bridge_for "$sandbox_net")
ensure_top INPUT -i "$sandbox_br" -p tcp --dport 18810 -j REJECT

# Optional transparent gateway mode (#218 Phase 3): allow traffic routed into
# pdstz-tun0 (gVisor netstack) and reject any direct outbound NAT bypass.
# Install these BEFORE the internal-network and metadata REJECT rules below so
# the REJECT rules stay above -o pdstz-tun0 -j ACCEPT in DOCKER-USER.
if [ "${PdsTz_SANDBOX_TRANSPARENT:-false}" = "true" ] || [ "${PdsTz_SANDBOX_TRANSPARENT:-0}" = "1" ]; then
  ensure DOCKER-USER -i "$sandbox_br" ! -o "$sandbox_br" -j REJECT
  if iptables -C DOCKER-USER -i "$sandbox_br" -j PdsTz_GW_FWD 2>/dev/null; then
    iptables -D DOCKER-USER -i "$sandbox_br" -o "$tun_dev" -j ACCEPT 2>/dev/null || true
    ensure_top DOCKER-USER -i "$sandbox_br" -j PdsTz_GW_FWD
  else
    ensure DOCKER-USER -i "$sandbox_br" -o "$tun_dev" -j ACCEPT
  fi
  ensure DOCKER-USER -i "$tun_dev" -o "$sandbox_br" -j ACCEPT
fi

# If the PdsTz control-plane container is directly attached to pdstz-sandbox
# (SNAT-free source IP attribution, #218), allow ONLY sandbox -> PdsTz :18811
# (plus established return packets) while keeping enable_icc=false between
# sandbox containers and explicitly rejecting :18810.
pdstz_sbx_ip=""
pdstz_ct=$(docker ps --filter "network=$sandbox_net" --format '{{.Names}}' | awk '/pdstz/ && !/pdstz-sbx-/ {print; exit}')
if [ -n "$pdstz_ct" ]; then
  pdstz_sbx_ip=$(docker inspect "$pdstz_ct" --format "{{with index .NetworkSettings.Networks \"$sandbox_net\"}}{{.IPAddress}}{{end}}")
  if [ -n "$pdstz_sbx_ip" ]; then
    ensure DOCKER-USER -i "$sandbox_br" -o "$sandbox_br" -d "$pdstz_sbx_ip/32" -p tcp --dport 18810 -j REJECT
    ensure DOCKER-USER -i "$sandbox_br" -o "$sandbox_br" -s "$pdstz_sbx_ip/32" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
    ensure DOCKER-USER -i "$sandbox_br" -o "$sandbox_br" -d "$pdstz_sbx_ip/32" -p tcp --dport 18811 -j ACCEPT
  fi
fi

ensure_top DOCKER-USER -i "$sandbox_br" -d 169.254.169.254/32 -j REJECT

# Block ALL compose internal networks (exact pdstz-internal and any legacy
# <project>_pdstz-internal) at the top of DOCKER-USER so sandbox containers can
# never reach postgres, docker-socket-proxy (:2375), or the admin port.
internal_nets=$(docker network ls --format '{{.Name}}' | awk '$0 == "pdstz-internal" || $0 ~ /[_-]pdstz-internal$/ {print}')
for internal_net in $internal_nets; do
  for internal_cidr in $(docker network inspect "$internal_net" --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' 2>/dev/null || true); do
    case "$internal_cidr" in *:*|"") continue ;; esac
    ensure_top DOCKER-USER -i "$sandbox_br" -d "$internal_cidr" -j REJECT
    # Only allow :18811 via internal_cidr when PdsTz is not directly attached to
    # pdstz-sandbox (legacy published-port DNAT mode). Never allow :2375/:5432/:18810.
    if [ -z "$pdstz_sbx_ip" ]; then
      ensure_top DOCKER-USER -i "$sandbox_br" -d "$internal_cidr" -p tcp --dport 18811 -j RETURN
    else
      iptables -t filter -D DOCKER-USER -i "$sandbox_br" -d "$internal_cidr" -p tcp --dport 18811 -j RETURN 2>/dev/null || true
    fi
  done
done

echo "sandbox firewall applied on $sandbox_br"

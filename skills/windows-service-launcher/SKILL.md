---
name: windows-service-launcher
description: "Kali/Linux 多服务一键启动失败时用:启动顺序、Python Popen 后台拉起模式、端口/日志排障诊断纪律（历史目录名保留）。"
---

# SKILL: Kali/Linux 多服务启动器与排障（Popen / systemd / 端口）

## 触发条件
Kali/Linux 上多组件服务栈（PG/代理池/vshell/DSH/后端/MCP）启动失败、端口冲突、服务启动后即退出或日志无输出。

## 启动顺序（参考 `scripts/start-linux.sh`）
1. PostgreSQL `:5433`（先 `pg_isready -h 127.0.0.1 -p 5433`）
2. 代理池 `python3 resources/proxy-pool/pool-engine.py --port 19991`
3. C2：`PdsTz_C2_BACKEND=vshell`，`c2-vshell/vshell`（`:8095`，`conf/setting.conf` 0600）+ 免登录代理 `:8096`
4. DSH：`node scripts/dsh-linux/dsh-host.mjs`（`:43110`）
5. 后端：`/root/Desktop/PdsTz/pdstz`（`:8787`，兼容 `:8080`，traffic `:8789`）

优先使用幂等脚本：`cd /root/Desktop/PdsTz && bash scripts/start-linux.sh --daemon`。

## Python Popen 后台启动模式
```python
import subprocess, os, time
log = open('/tmp/pdstz.log', 'w', encoding='utf-8')
proc = subprocess.Popen(
    ['/root/Desktop/PdsTz/pdstz'],
    cwd='/root/Desktop/PdsTz',
    env={**os.environ, 'PdsTz_DSH_HOME': '/root/Desktop/PdsTz'},
    stdout=log, stderr=subprocess.STDOUT,
    start_new_session=True,
)
print('pid=', proc.pid)
```
- 不要用阻塞式 `Popen.wait()`；启动后轮询健康检查（≤30s）。
- 记录 PID 到运行目录/日志，便于重启；停止时先 `SIGTERM`，超时再 `SIGKILL`。

## 排障顺序
1. **看日志**：`tail -n 100 /tmp/pdstz.log` / `journalctl -u pdstz -n 100 --no-pager`
2. **查端口**：`ss -ltnp | grep -E '8787|8080|8789|8095|8096|19991|43110|5433'`
3. **查进程**：`ps -ef | grep -E 'pdstz|dsh-host|pool-engine|vshell' | grep -v grep`
4. **查存活环境**：`tr '\0' '\n' < /proc/<pid>/environ | grep PdsTz_`
5. **健康检查**：`curl -fsS http://127.0.0.1:8787/api/health`；深度自检 `curl -fsS http://127.0.0.1:8787/api/dsh/selfcheck`
6. **诊断下钻**：进程存活但接口异常时，先查启动日志/配置/数据库，不反复重启刷屏。

## 常见坑
- 端口被占用：先确认占用进程是否本平台；不要直接 kill 无关服务。
- 后台进程无输出：检查 stdout/stderr 重定向与缓冲；Python 加 `-u`。
- systemd 环境变量缺失：写入 `scripts/systemd/pdstz.service` 的 `Environment=`/`EnvironmentFile=`。
- 权限问题：状态文件（如 `data/dsh-linux.json`/`dsh-port.json`）保持 0600，检查服务运行用户属主。
- `sh` 为 dash：启动脚本用 `bash` 执行，并用 `sh -n` 做语法检查。

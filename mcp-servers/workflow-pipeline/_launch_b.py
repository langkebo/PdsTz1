"""
_launch_b.py — B线一键启动器 v2（修复URL重复拼接）

用法:
  python _launch_b.py <IP> <PORT1> <PORT2> ...        # IP + 端口列表
  python _launch_b.py http://IP:PORT1 http://IP:PORT2  # 完整URL列表
  python _launch_b.py                                  # 从 bline_targets.txt 读

启动方式（弹窗，不阻塞AI）:
  1. os.system('start "B线" cmd /c python bline.py')   ← 窗口独立运行
  2. 后台启动 _bline_waiter.py                           ← 自轮询处理

效果: AI 0中断，直接开浏览器打。随时调 _bline_check.py --new 看增量。
"""
import os, sys, subprocess, time

WORK_DIR = os.path.dirname(os.path.abspath(__file__))

def is_url(s):
    return s.startswith(('http://', 'https://'))

def main():
    # 1. 构建目标列表
    if len(sys.argv) > 1:
        if is_url(sys.argv[1]):
            # 所有参数都是完整URL: http://IP:PORT1 http://IP:PORT2
            targets = sys.argv[1:]
        elif len(sys.argv) > 2:
            # 第一个是IP/域名, 后面是端口
            targets = [f"http://{sys.argv[1]}:{p}" for p in sys.argv[2:]]
        else:
            # 只有一个参数，是IP/域名
            targets = [f"http://{sys.argv[1]}"]

        # 写 bline_targets.txt
        with open(os.path.join(WORK_DIR, "bline_targets.txt"), 'w', encoding='utf-8') as f:
            for t in targets:
                f.write(t + '\n')
        print(f"[launch] 目标列表 ({len(targets)}):")
        for t in targets:
            print(f"  {t}")
    else:
        targets = None
        print("[launch] 从 bline_targets.txt 读取目标")

    # 2. 异步启动 bline.py（不阻塞；Windows 新控制台 / POSIX 独立会话）
    print(f"[launch] 启动B线 ...")
    if os.name == "nt":
        os.system(f'start "B线-{sys.argv[1] if len(sys.argv)>1 else "auto"}" cmd /c cd /d {WORK_DIR} && python bline.py')
    else:
        subprocess.Popen([sys.executable, os.path.join(WORK_DIR, "bline.py")],
                         cwd=WORK_DIR, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 3. 后台启动 waiter（自轮询处理）
    waiter_py = os.path.join(WORK_DIR, "_bline_waiter.py")
    log_file = os.path.join(WORK_DIR, "results", "logs", "_waiter.log")
    os.makedirs(os.path.join(WORK_DIR, "results", "logs"), exist_ok=True)

    _log_f = open(log_file, 'w', encoding='utf-8')
    _popen_kw = dict(cwd=WORK_DIR, stdout=_log_f, stderr=subprocess.STDOUT)
    if os.name == "nt":
        _popen_kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        _popen_kw["start_new_session"] = True
    subprocess.Popen([sys.executable, waiter_py], **_popen_kw)

    print(f"[launch] B线已启动（窗口独立运行中）")
    print(f"[launch] 后台waiter已启动 -> results/logs/_waiter.log")
    print(f"[launch] 查看增量: python _bline_check.py --new")
    print(f"[launch] 开浏览器继续打，0中断")

if __name__ == '__main__':
    main()

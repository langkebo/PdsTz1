"""
_agent_ctl.py — Agent 状态检查 + 恢复工具

用法:
  python _agent_ctl.py status         查看所有Agent状态
  python _agent_ctl.py kill <name>    强制停止Agent (TaskStop)
  python _agent_ctl.py restart <name> 重新启动Agent
  python _agent_ctl.py clean          清理残血状态文件
"""
import os, sys, json, time, glob, subprocess

BASE = os.path.dirname(os.path.abspath(__file__))

def get_heartbeats():
    """读所有 Agent 心跳文件，返回列表"""
    agents = []
    for f in sorted(glob.glob(os.path.join(BASE, "_agent_*_heartbeat.json"))):
        try:
            with open(f, 'r') as fh:
                data = json.load(fh)
            data["file"] = os.path.basename(f)
            agents.append(data)
        except:
            agents.append({"file": os.path.basename(f), "status": "broken"})
    return agents

def status_all():
    agents = get_heartbeats()
    if not agents:
        print("[agent] 没有运行中的 Agent")
        return

    now = time.time()
    print(f"[agent] 发现 {len(agents)} 个 Agent:")
    for a in agents:
        name = a.get("name", a["file"])
        status = a.get("status", "?")
        last = a.get("last_heartbeat", 0)
        age = int(now - last) if last else -1
        task = a.get("task", "?")
        progress = a.get("progress", "?")

        alive = age < 60  # 60秒无心跳=死亡
        alive_str = "🟢" if alive else "🔴"
        print(f"  {alive_str} {name}")
        print(f"      状态: {status}  心跳: {age}s前  任务: {task}")
        print(f"      进度: {progress}")
        if not alive:
            print(f"      建议: python _agent_ctl.py kill {name}")

def kill_agent(name):
    """通知主线程 TaskStop 一个 Agent"""
    print(f"[agent] 请求停止 {name}")
    print(f"[agent] 请在主线程执行: TaskStop(task_id={name})")
    # 同时清理心跳文件
    for f in glob.glob(os.path.join(BASE, f"_agent_*_heartbeat.json")):
        try:
            with open(f) as fh:
                data = json.load(fh)
            if data.get("name") == name:
                os.remove(f)
                print(f"[agent] 已清理 {f}")
        except:
            pass

def clean_all():
    """清理所有心跳文件（Agent 全死后残留用）"""
    count = 0
    for f in glob.glob(os.path.join(BASE, "_agent_*_heartbeat.json")):
        os.remove(f)
        count += 1
    for f in glob.glob(os.path.join(BASE, "_agent_*_status.json")):
        os.remove(f)
        count += 1
    print(f"[agent] 已清理 {count} 个残留文件")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        status_all()
    elif sys.argv[1] == 'status':
        status_all()
    elif sys.argv[1] == 'kill' and len(sys.argv) > 2:
        kill_agent(sys.argv[2])
    elif sys.argv[1] == 'clean':
        clean_all()
    else:
        print("用法: python _agent_ctl.py [status|kill <name>|clean]")

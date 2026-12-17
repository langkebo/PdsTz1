"""
_agent_status.py — 查看所有 Agent 状态
用法: python _agent_status.py [agent_id]
"""
import os, json, glob

BASE = os.path.dirname(os.path.abspath(__file__))
PATTERN = os.path.join(BASE, "_agent_*_status.json")

def show_all():
    files = sorted(glob.glob(PATTERN))
    if not files:
        print("[agent] 无运行中的 Agent")
        return
    for f in files:
        try:
            with open(f, 'r') as fh:
                data = json.load(fh)
            aid = data.get("agent_id", "?")
            task = data.get("task", "?")
            status = data.get("status", "?")
            progress = data.get("progress", "?")
            target = data.get("current_target", "?")
            done = len(data.get("done_targets", []))
            failing = len(data.get("failing_targets", []))
            findings = data.get("key_findings", [])
            print(f"  [{aid}] {task}")
            print(f"        状态: {status} 进度: {progress}")
            print(f"        当前: {target}  已完成: {done}  失败: {failing}")
            if findings:
                print(f"        发现: {findings[-1]}")
        except:
            print(f"  [agent] {f} 读取失败")

def show_one(aid):
    f = os.path.join(BASE, f"_agent_{aid}_status.json")
    if not os.path.exists(f):
        print(f"[agent] Agent {aid} 不存在")
        return
    with open(f, 'r') as fh:
        data = json.load(fh)
    print(json.dumps(data, indent=2, ensure_ascii=False))

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        show_one(sys.argv[1])
    else:
        show_all()

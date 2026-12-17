"""
B线自动收割脚本 — 供CronCreate/Agent调用
用法: cd Des_workflow && python _bline_auto_harvest.py
产出: _bline_harvest_result.json (主线读这个文件消费)
"""
import json, os, sys, subprocess, time
from pathlib import Path

BASE = Path(__file__).parent
FEEDER = BASE / "_bline_feeder.py"
POLL = BASE / "_bline_poll.py"
RESULT_FILE = BASE / "_bline_harvest_result.json"

def run_script(script_path: Path, label: str) -> str:
    """运行Python脚本，返回stdout"""
    try:
        r = subprocess.run(
            [sys.executable, str(script_path), "--all"],
            capture_output=True, text=True, timeout=120,
            encoding="utf-8", errors="replace",
            cwd=str(BASE)
        )
        return r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return f"[{label}] TIMEOUT (120s)"
    except Exception as e:
        return f"[{label}] ERROR: {e}"

def parse_poll_output(output: str) -> dict:
    """从poll输出中解析JSON_BLOCK"""
    start = output.find("---JSON_BLOCK---")
    end = output.find("---JSON_END---")
    if start >= 0 and end >= 0:
        try:
            return json.loads(output[start+16:end].strip())
        except json.JSONDecodeError:
            pass
    # 兜底解析summary
    result = {"summary": {"tools_total": 0, "tools_done": 0, "targets": [], "findings": {}}, "findings_detail": {}}
    for line in output.split("\n"):
        if "需验证的端点" in line:
            pass
        if "all_done=True" in line:
            result["all_done"] = True
        if "all_done=False" in line:
            result["all_done"] = False
    return result

def main():
    print("=" * 60)
    print("B线自动收割 v1 —", time.strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 60)

    # Step 1: feeder
    print("\n[1/3] 运行 _bline_feeder.py ...")
    feed_out = run_script(FEEDER, "feeder")
    print(feed_out[:500])

    # Step 2: poll
    print("\n[2/3] 运行 _bline_poll.py ...")
    poll_out = run_script(POLL, "poll")
    print(poll_out[:1000])

    # Step 3: 解析结果
    print("\n[3/3] 解析结果...")
    result = parse_poll_output(poll_out)

    # 写入结果文件
    result["harvest_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    result["feeder_output"] = feed_out[:500]
    result["poll_output"] = poll_out[:1000]

    with open(RESULT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    # 输出摘要
    summary = result.get("summary", {})
    findings = summary.get("findings", {})
    detail = result.get("findings_detail", {})
    endpoints = detail.get("endpoints_to_test", [])
    exposures = detail.get("sensitive_exposures", [])

    print(f"\n{'='*60}")
    print(f"收割完成!")
    print(f"  目标: {summary.get('targets', [])}")
    print(f"  新端点: {len(endpoints)}个")
    print(f"  敏感泄露: {len(exposures)}个")
    print(f"  全部完成: {result.get('all_done', False)}")
    print(f"  结果文件: {RESULT_FILE}")
    print(f"{'='*60}")

    # 如果有新发现，打印详细信息
    if endpoints:
        print("\n🔥 新端点需验证:")
        for ep in endpoints:
            print(f"  → {ep}")
    if exposures:
        print("\n🔥 敏感泄露发现:")
        for ex in exposures:
            print(f"  → {ex}")

    return result

if __name__ == "__main__":
    main()

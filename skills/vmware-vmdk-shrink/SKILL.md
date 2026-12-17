---
name: vmware-vmdk-shrink
description: "压缩 VMware Windows 虚拟机 VMDK 占用时用:先做 VM 内清理与 sdelete -z 置零,再收缩虚拟磁盘。"
---

# VMware VMDK 磁盘压缩(Windows 10 VM)


## When to Use

- A VMware Windows guest's VMDK has grown while the guest still has free space

**Not for**: non-VMware platforms, or a disk that is genuinely full inside the guest.

## 原理
动态 VMDK 删除文件后宿主机不自动回收空间。必须先**在 VM 内部清理 + 空闲填零**(sdelete -z)，关机后再到**宿主机**做 Compact。有快照时紧缩无效，须先删快照。

## 前置检测(execute_code 只读)
```python
# 1. 确认本机是不是 VM + 介质类型
Get-CimInstance Win32_ComputerSystem | Select Manufacturer,Model,HypervisorPresent
Get-CimInstance Win32_ComputerSystemProduct | Select Vendor,Name   # VMware20,1 等
Get-PhysicalDisk | Select FriendlyName,MediaType,BusType           # SSD 介质则跳过 defrag
# 2. 还原点占用
vssadmin list shadowstorage
# 3. hiberfil 是否存在(存在才需 powercfg -h off)
os.path.exists(r"C:\hiberfil.sys")
```
判断：Manufacturer=VMware, Inc. + HypervisorPresent=True = 本机就是 VM，流程可直接执行。

## 执行步骤
1. **删卷影副本**(常占几~几十 GB)：`vssadmin delete shadows /all /quiet`（管理员）
2. **清临时文件**(被占用文件忽略)：用户 %TEMP%、C:\Windows\Temp、SoftwareDistribution\Download 逐个删
3. **跳过项判断**：
   - hiberfil.sys 不存在 → 跳过 `powercfg -h off`
   - MediaType=SSD → 跳过 defrag(无收益且拖慢填零)
   - cleanmgr 是 GUI 交互 → 用直接清目录等价替代
4. **下载 SDelete**：`https://download.sysinternals.com/files/SDelete.zip` → 解压到 C:\Sysinternals\
5. **填零(关键)**：`C:\Sysinternals\sdelete64.exe -accepteula -z C:` —— **必须后台跑 + 50s 轮询**，129GB 空闲约需 3-5 分钟(本机 NVMe 实测)；用户铁律单次调用不超 1 分钟
6. **宿主机步骤(VM 内做不了，必须告知用户)**：删全部快照 → 关机 → VMware Workstation 右键 VM → Settings → Hard Disk → Utilities → **Compact**（或 `vmware-vdiskmanager -k "xxx.vmdk"`）

## 坑与技巧
- **sdelete 日志是 UTF-16-LE 编码**(重定向到文件后)！`raw.decode('utf-16-le')` 才能读到 "Zeroing free space... 100%" / "Purging MFT files";按 gbk 读会看到 \x00 穿插的乱码。百分比进度解析：`re.findall(r'(\d+)\s*%', txt)`
- 进度判活：`tasklist /FI "PID eq <pid>"` 里找 "sdelete64"
- 完成标志：日志尾部 "Purging MFT files: 1 drive cleaned."
- 填零很快时进度日志行数暴涨(1 分钟 100+ 行)，轮询脚本不要整日志 print，只取尾部
- 本机无 Git Bash 时 terminal 工具不可用，全部走 execute_code 的 subprocess(powershell 输出 GBK，需 decode('gbk', errors='replace'))
- SDelete 下载 URL 不常变；sdelete64.exe 留在 C:\Sysinternals\ 可复用
- 压缩收益上限 = VM 内空闲空间(填零部分)；实际回收看 VMDK 已分配大小与快照

## 验证
- vssadmin list shadowstorage → 归零
- 日志尾部出现 "1 drive cleaned" → 填零完成
- 宿主机 Compact 完成后检查 VMDK 文件大小明显减小

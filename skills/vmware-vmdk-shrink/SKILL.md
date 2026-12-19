---
name: vmware-vmdk-shrink
description: "压缩 VMware Linux/Kali 虚拟机 VMDK 占用时用:先做 VM 内清理与空闲块回收/填零,再在宿主机收缩虚拟磁盘。"
---

# VMware VMDK 磁盘压缩 (Linux/Kali VM)

## When to Use
- VMware Linux/Kali guest 的 VMDK 在删除文件后仍占用宿主机空间，而 guest 内仍有空闲空间。
- **不适用**：非 VMware 平台，或 guest 磁盘确实已满。

## 原理
动态 VMDK 删除文件后宿主机不自动回收空间。必须先在 VM 内清理并**回收/填零空闲块**，关机后再在宿主机做 compact。存在快照时紧缩无效，须先删除快照。

## 步骤（guest 内，Kali/Linux）
1. 清理包缓存与日志：
   ```bash
   sudo apt-get clean
   sudo journalctl --vacuum-size=100M
   rm -rf ~/.cache/* /tmp/* 2>/dev/null || true
   ```
2. 回收文件系统空闲块（ext4/xfs 等）：
   ```bash
   sudo fstrim -av
   ```
   若文件系统不支持 `fstrim`，可用 `zerofree`（需在只读/救援模式挂载）：
   ```bash
   sudo zerofree -v /dev/sdX
   ```
3. 确认剩余空间：`df -h`，确保有足够空闲空间再关机。
4. 关闭虚拟机：`sudo poweroff`。

## 宿主机（VMware 所在主机）
1. 删除不需要的快照（快照存在时紧缩无效）。
2. 使用 VMware 自带工具紧缩（路径按安装位置）：
   - Linux 主机：`vmware-vdiskmanager -k /path/to/disk.vmdk`
   - VMware Workstation GUI：虚拟机设置 → 磁盘 → Compact（紧缩）。
3. 完成后启动 VM，确认 `df -h` 与宿主机磁盘占用均正常。

## 注意
- 不要在挂载可写状态下运行 `zerofree`；先 `umount` 或以只读/救援模式挂载。
- 操作前备份重要数据；紧缩耗时与空闲空间大小相关，需后台运行并定期查看进度。
- 不使用依赖外部清理工具的旧式方案。

package server

import (
	"io"
	"log"
	"os"
	"path/filepath"

	"github.com/langkebo/PdsTz1/config"
)

// ============================================================================
// DSH 首次启动自举（P0-1）：出厂种子 seed → dsh-home
//
// 设计（对齐 dsh-home-seed/README-FIRST-RUN.txt 与 docs/DSBOT-TEAM-PRESETS.md §6.2）：
//   - 仅当 dsh-home\bot\state.json 不存在时，把 dsh-home-seed\bot\ 复制过去；
//   - 已有团队时绝不覆盖（保留用户自己的 Bot/群/会话）；
//   - 幂等：复制完成后写 dsh-home\.seeded 标记文件，之后直接跳过。
//
// 这样无论从 start-all.bat 启动还是直接跑 pdstz.exe，换目录/新机器都能自举出
// 7 Bot + 1 群的出厂预设团队。
// ============================================================================

const seedMarkerFile = ".seeded"

// ensureDSHSeed 确保 dsh-home 下的出厂种子已就位（幂等）。
// home 为 config.DSHHome()（即包根，含 dsh-home 子目录）。
// 返回 true 表示本次执行了复制（首次自举）。
func ensureDSHSeed(home string) bool {
	if home == "" {
		return false
	}
	dshHome := filepath.Join(home, "dsh-home")
	statePath := filepath.Join(dshHome, "bot", "state.json")
	seedDir := filepath.Join(home, "dsh-home-seed", "bot")
	seedState := filepath.Join(seedDir, "state.json")

	// 已有团队（或已自举过）：绝不覆盖。
	if fileExists(statePath) || fileExists(filepath.Join(dshHome, seedMarkerFile)) {
		return false
	}
	if !fileExists(seedState) {
		return false
	}
	// 复制 seed/bot 下所有文件到 dsh-home/bot。
	dstDir := filepath.Join(dshHome, "bot")
	if err := copyDirFiles(seedDir, dstDir); err != nil {
		log.Printf("[dsh-seed] 复制出厂种子失败: %v", err)
		return false
	}
	// 写标记。
	_ = os.WriteFile(filepath.Join(dshHome, seedMarkerFile), []byte("seeded from dsh-home-seed\n"), 0o644)
	log.Printf("[dsh-seed] 首次启动：已从 dsh-home-seed 初始化出厂 Bot 团队（7 Bot / 1 群）")
	return true
}

// ensureDSHSeedOnStart 在 DSH 拉起前调用：用 config.DSHHome() 做 seed 自举。
// 独立成函数便于单测与 server.go 调用。
func ensureDSHSeedOnStart() bool {
	home := config.DSHHome()
	if home == "" {
		return false
	}
	return ensureDSHSeed(home)
}

// copyDirFiles 把 srcDir 下的文件（递归）复制到 dstDir，不覆盖已存在的同名文件。
func copyDirFiles(srcDir, dstDir string) error {
	return filepath.Walk(srcDir, func(src string, info os.FileInfo, err error) error {
		if err != nil {
			return err
		}
		rel, rerr := filepath.Rel(srcDir, src)
		if rerr != nil {
			return rerr
		}
		if rel == "." {
			return os.MkdirAll(dstDir, 0o755)
		}
		dst := filepath.Join(dstDir, rel)
		if info.IsDir() {
			return os.MkdirAll(dst, 0o755)
		}
		if fileExists(dst) {
			return nil // 不覆盖已有文件
		}
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return err
		}
		return copyFile(src, dst)
	})
}

// copyFile 复制单个文件。
func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.OpenFile(dst, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return err
	}
	defer out.Close()
	if _, err := io.Copy(out, in); err != nil {
		return err
	}
	return out.Sync()
}

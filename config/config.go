// Package config loads runtime configuration from a JSON file, with environment
// variables taking precedence. Currently it carries the PostgreSQL connection.
package config

import (
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

// Database is the PostgreSQL connection config. Either set DSN directly, or set
// the component fields and a DSN is assembled from them.
type Database struct {
	DSN      string `json:"dsn"`
	Host     string `json:"host"`
	Port     int    `json:"port"`
	User     string `json:"user"`
	Password string `json:"password"`
	DBName   string `json:"dbname"`
	SSLMode  string `json:"sslmode"`
}

// DSH 是 DSH 内核（DeepSeek Harness，原 DesBot 的「脑」）的接入配置。
// DSH 是独立进程（Electron/Node，默认 :18813），ARTEX 后端通过它做 AI 决策与
// 工具执行；两者松耦合：HTTP iframe 桥接 + MCP 工具 + 数据双写。
type DSH struct {
	// Home 是 DSH 运行目录（含 dsh-home/ 与 dsh-linux/）。为空表示未接入。
	Home string `json:"dsh_home"`
	// Port 是 DSH Web 端口，默认 18813。
	Port int `json:"dsh_port"`
	// Exe 是 DSH 可执行文件名（相对 Home），默认 PdsTzTeam.exe（兼容旧的 DesRedTeam.exe）。
	Exe string `json:"dsh_exe"`
	// AutoStart 为 true 时，后端启动后自动拉起 DSH 内核（默认 false：由用户
	// 手动启动或点「启动 DSH」）。需要 Home 已配置。
	AutoStart bool `json:"dsh_auto_start"`
}

// DesShell 是 DesShell（C2，server_winsvc.exe）的接入配置。
// 留空时按环境变量 PdsTz_DESHELL_HOME > <DSH home>/c2 > <BaseDir>/c2 > 自动探测。
//
// 跨平台（docs/跨平台兼容与C2替换方案-2026-12-19.md）：
//   - Windows 用 DesShell（server_winsvc.exe）；Linux/Kali 用 vshell 替代。
//   - backend/URL/账号可在此配置（env 优先）：env PdsTz_C2_BACKEND / PdsTz_VSHELL_*。
type DesShell struct {
	// Home 是 DesShell 运行目录（含 server_winsvc.exe 与 www/）。为空表示自动探测。
	Home string `json:"home"`
	// AutoStart 为 true 时，后端启动后自动拉起 C2 面板（默认 false：手动/点按钮）。
	AutoStart bool `json:"auto_start"`
	// Backend 选择 C2 后端：auto（默认，按平台探测）| deshell | vshell。
	Backend string `json:"backend,omitempty"`
	// VshellURL 是 vshell 面板根地址（如 http://127.0.0.1:8095）。为空按端口推导。
	VshellURL string `json:"vshell_url,omitempty"`
	// VshellUser/VshellPass 是 vshell 登录账号（vshell_mcp 双头认证用）。
	VshellUser string `json:"vshell_user,omitempty"`
	VshellPass string `json:"vshell_pass,omitempty"`
}

// Config is the on-disk config file shape.
type Config struct {
	Database Database `json:"database"`
	SkillDir string   `json:"skill_dir"`
	DSH      DSH      `json:"dsh"`
	DesShell DesShell `json:"deshell"`
}

// BaseDir is the directory that anchors all runtime artifacts (config.json and
// the data/ store). It is the directory the running binary lives in, so a
// distributed executable keeps its files next to itself on any OS (Windows,
// Linux, …) regardless of the working directory it is launched from.
//
// When launched via `go run`, the binary is throwaway: it sits either in a temp
// build dir (cache miss → fresh link) OR straight inside the Go build cache
// (cache hit → run from $GOCACHE/.../...-d). We detect both and fall back to the
// current working directory so dev artifacts (data/, transcripts) and config
// resolve against the project dir, not the throwaway binary's location.
func BaseDir() string {
	exe, err := os.Executable()
	if err != nil {
		return "."
	}
	dir := filepath.Dir(exe)
	if isGoRunDir(dir) {
		return "." // throwaway `go run` binary → use CWD
	}
	return dir
}

// isGoRunDir reports whether dir is where `go run` parked its executable: under
// the system temp dir (cache miss), or anywhere inside a Go build cache
// (…/go-build/…, the cache-hit case — NOT under os.TempDir(), which is why the
// old temp-only check failed intermittently). In both cases the binary is
// throwaway, so config/data must resolve against the CWD.
func isGoRunDir(dir string) bool {
	if tmp := os.TempDir(); tmp != "" {
		if rel, err := filepath.Rel(tmp, dir); err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
			return true
		}
	}
	for _, seg := range strings.Split(filepath.ToSlash(dir), "/") {
		if seg == "go-build" {
			return true
		}
	}
	return false
}

// Path returns the config file path. Resolution order:
//  1. env PdsTz_CONFIG (explicit override)
//  2. ./config.json in the current working directory (running from the project
//     dir — robust no matter where `go run` placed the temp/cached binary)
//  3. config.json next to the executable (a distributed binary keeps it beside)
//
// The first existing file wins. If none exist, the CWD path is returned so the
// "not found" message points at the project dir the user most likely expected.
func Path() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_CONFIG")); v != "" {
		return v
	}
	var candidates []string
	if cwd, err := os.Getwd(); err == nil {
		candidates = append(candidates, filepath.Join(cwd, "config.json"))
	}
	candidates = append(candidates, filepath.Join(BaseDir(), "config.json"))
	for _, c := range candidates {
		if _, err := os.Stat(c); err == nil {
			return c
		}
	}
	return candidates[0]
}

// Load reads and parses the config file. A missing/unreadable file yields a zero
// Config (so callers fall back to defaults) rather than an error.
func Load() Config {
	var c Config
	b, err := os.ReadFile(Path())
	if err != nil {
		return c
	}
	_ = json.Unmarshal(b, &c)
	return c
}

// ResolveConfiguredPath 把 config.json 里的路径解析为绝对路径：
//
//	绝对路径 → 原样返回；
//	相对路径 → 相对可执行文件所在目录（BaseDir()）解析，而不是当前工作目录。
//
// 这样整包拷到任意盘/目录后，config.json 里写 "dsh-home/..." 这类相对路径依然成立，
// 不依赖启动时的 CWD（双击 / 计划任务 / 快捷方式启动都一致）。
func ResolveConfiguredPath(p string) string {
	p = strings.TrimSpace(p)
	if p == "" {
		return ""
	}
	if filepath.IsAbs(p) {
		return p
	}
	return filepath.Join(BaseDir(), p)
}

// SkillDir returns the skill root directory with precedence:
//
//	env PdsTz_SKILL_DIR  >  config file (skill_dir)  >  BaseDir()/skills
//
// The directory is created if it does not exist.
func SkillDir() string {
	var d string
	if v := strings.TrimSpace(os.Getenv("PdsTz_SKILL_DIR")); v != "" {
		d = v
	} else if v := strings.TrimSpace(Load().SkillDir); v != "" {
		d = ResolveConfiguredPath(v)
	} else {
		d = filepath.Join(BaseDir(), "skills")
	}
	_ = os.MkdirAll(d, 0o755)
	return d
}

// DSHHome 返回 DSH 运行目录（DSH 内核 = DeepSeek Harness，原 DesBot 的「脑」）：
//
//	env PdsTz_DSH_HOME > config file (dsh.dsh_home) > "" (未接入)
//
// config 中的相对路径按可执行文件所在目录解析（见 ResolveConfiguredPath），
// 便于整包拷贝到任意盘/目录后直接运行。
// 空串表示未配置 DSH 内核，后端照常运行（DSH 是可选增强，不阻塞主链路）。
func DSHHome() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DSH_HOME")); v != "" {
		return v
	}
	if v := strings.TrimSpace(Load().DSH.Home); v != "" {
		return ResolveConfiguredPath(v)
	}
	return ""
}

// DSHPort 返回 DSH Web 端口（默认 18813；2026-12-20 起从 43110 迁移到 18810 段，
// 与武器库其它项目端口隔离）。
func DSHPort() int {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DSH_PORT")); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 {
			return n
		}
	}
	if n := Load().DSH.Port; n > 0 {
		return n
	}
	return 18813
}

// SelfPort 返回 PdsTz 后端自己的监听端口（环境变量 PdsTz_PORT，默认 18810）。
// 供双写目标（pentrack/platform-vuln）与 DSH 子进程回连地址使用。
func SelfPort() int {
	if v := strings.TrimSpace(os.Getenv("PdsTz_PORT")); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 {
			return n
		}
	}
	return 18810
}

// DSHExe 返回 DSH 可执行文件名（相对 DSHHome，默认 PdsTzTeam.exe；旧版 DesRedTeam.exe 兼容）。
func DSHExe() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DSH_EXE")); v != "" {
		return v
	}
	if v := strings.TrimSpace(Load().DSH.Exe); v != "" {
		return v
	}
	return "PdsTzTeam.exe"
}

// DSHAutoStart 返回是否在后端启动后自动拉起 DSH 内核。
//
//	env PdsTz_DSH_AUTOSTART(1/true/yes/on) > config file (dsh.dsh_auto_start) > false
//
// 默认 false：DSH 是可选增强，未显式开启时保持手动启动。
func DSHAutoStart() bool {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DSH_AUTOSTART")); v != "" {
		return parseBool(v)
	}
	return Load().DSH.AutoStart
}

// DesShellHome 返回 DesShell 运行目录（含 server_winsvc.exe 与 www/）：
//
//	env PdsTz_DESHELL_HOME > config file (deshell.home) > "" (自动探测)
//
// config 中的相对路径按可执行文件所在目录解析（见 ResolveConfiguredPath）。
func DesShellHome() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_HOME")); v != "" {
		return v
	}
	return ResolveConfiguredPath(Load().DesShell.Home)
}

// DesShellAutoStart 返回是否在后端启动后自动拉起 DesShell C2 面板。
//
//	env PdsTz_DESHELL_AUTOSTART(1/true/yes/on) > config file (deshell.auto_start) > false
func DesShellAutoStart() bool {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_AUTOSTART")); v != "" {
		return parseBool(v)
	}
	return Load().DesShell.AutoStart
}

// C2Backend 返回 C2 后端选择：auto | deshell | vshell。
//
//	env PdsTz_C2_BACKEND > config file (deshell.backend) > ""（auto）
func C2Backend() string {
	if v := strings.ToLower(strings.TrimSpace(os.Getenv("PdsTz_C2_BACKEND"))); v != "" {
		return v
	}
	return strings.ToLower(strings.TrimSpace(Load().DesShell.Backend))
}

// VshellURL 返回 vshell 面板地址：env PdsTz_VSHELL_URL > config deshell.vshell_url > ""。
func VshellURL() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_VSHELL_URL")); v != "" {
		return v
	}
	return strings.TrimSpace(Load().DesShell.VshellURL)
}

// VshellUser 返回 vshell 登录用户名：
//
//	env PdsTz_VSHELL_USER > config deshell.vshell_user > c2-vshell/conf/setting.conf(web_username)
func VshellUser() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_VSHELL_USER")); v != "" {
		return v
	}
	if v := strings.TrimSpace(Load().DesShell.VshellUser); v != "" {
		return v
	}
	return vshellConfValue("web_username")
}

// VshellPass 返回 vshell 登录密码：
//
//	env PdsTz_VSHELL_PASS > config deshell.vshell_pass > c2-vshell/conf/setting.conf(web_password)
//
// 密码不再写入 config.json（避免明文入库）；留空时直接读 vshell 自己的运行配置。
func VshellPass() string {
	if v := os.Getenv("PdsTz_VSHELL_PASS"); v != "" {
		return v
	}
	if v := strings.TrimSpace(Load().DesShell.VshellPass); v != "" {
		return v
	}
	return vshellConfValue("web_password")
}

// vshellConfValue 从 <BaseDir>/c2-vshell/conf/setting.conf 读取一个 key=value。
// 读不到文件或键时返回空串（vshell 未部署/未配置时的正常降级）。
func vshellConfValue(key string) string {
	b, err := os.ReadFile(filepath.Join(BaseDir(), "c2-vshell", "conf", "setting.conf"))
	if err != nil {
		return ""
	}
	for _, line := range strings.Split(string(b), "\n") {
		line = strings.TrimSpace(strings.TrimSuffix(line, "\r"))
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		k, v, ok := strings.Cut(line, "=")
		if ok && strings.TrimSpace(k) == key {
			return strings.TrimSpace(v)
		}
	}
	return ""
}

func parseBool(v string) bool {
	switch strings.ToLower(strings.TrimSpace(v)) {
	case "1", "true", "yes", "on":
		return true
	}
	return false
}

// PostgresDSN resolves the connection string with precedence:
//
//	env PdsTz_PG_DSN  >  config file (database.dsn, or assembled from fields)
//
// There is NO built-in fallback: when neither source supplies a database config,
// it returns an error naming the config path it inspected, so startup fails loudly
// instead of silently connecting to a wrong default. source describes where the
// DSN came from (for startup logging).
func PostgresDSN() (dsn, source string, err error) {
	if v := strings.TrimSpace(os.Getenv("PdsTz_PG_DSN")); v != "" {
		return v, "环境变量 PdsTz_PG_DSN", nil
	}
	db := Load().Database
	if d := strings.TrimSpace(db.DSN); d != "" {
		return d, "配置文件 " + Path() + " (database.dsn)", nil
	}
	if db.Host != "" || db.DBName != "" || db.User != "" {
		return db.buildDSN(), "配置文件 " + Path() + " (database 字段)", nil
	}
	return "", "", fmt.Errorf("未找到数据库配置：环境变量 PdsTz_PG_DSN 未设置，且配置文件 %s 未提供 database（dsn 或 host/user/dbname）。请创建该配置文件或设置环境变量后重试", Path())
}

func (d Database) buildDSN() string {
	host := d.Host
	if host == "" {
		host = "127.0.0.1"
	}
	port := d.Port
	if port == 0 {
		port = 5432
	}
	ssl := d.SSLMode
	if ssl == "" {
		ssl = "disable"
	}
	u := url.URL{
		Scheme: "postgres",
		Host:   host + ":" + strconv.Itoa(port),
		Path:   "/" + d.DBName,
	}
	if d.User != "" {
		if d.Password != "" {
			u.User = url.UserPassword(d.User, d.Password)
		} else {
			u.User = url.User(d.User)
		}
	}
	u.RawQuery = url.Values{"sslmode": {ssl}}.Encode()
	return u.String()
}

// String is a redacted view of the resolved DSN (password masked) for logging.
func Redact(dsn string) string {
	u, err := url.Parse(dsn)
	if err != nil {
		return dsn
	}
	if u.User != nil {
		if _, hasPw := u.User.Password(); hasPw {
			u.User = url.UserPassword(u.User.Username(), "****")
		}
	}
	return fmt.Sprintf("%s", u.String())
}

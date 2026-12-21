package server

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/Autumn-27/norma/skill"
)

// TestShippedOfficeSkillsLoadable 验证并入的 office-* 技能能被 norma 的
// skill.LoadDir 识别（frontmatter 解析出 name/description）。
// 加载器默认对所有 agent 不可见，需要在「系统 → Skill」页按需勾选可见。
func TestShippedOfficeSkillsLoadable(t *testing.T) {
	root := filepath.Join("..", "skills")
	reg, err := skill.LoadDir(root)
	if err != nil {
		t.Fatalf("LoadDir(%s): %v", root, err)
	}
	want := []string{
		"office", "office-docx", "office-pptx", "office-xlsx",
		"office-render", "office-recalculate", "office-export-pdf", "office-tools",
	}
	got := map[string]skill.Skill{}
	for _, s := range reg.List() {
		got[s.Name] = s
	}
	for _, name := range want {
		s, ok := got[name]
		if !ok {
			t.Errorf("office skill %q not loaded", name)
			continue
		}
		if s.Description == "" {
			t.Errorf("office skill %q has empty description (frontmatter not parsed)", name)
		}
		if s.Instructions == "" {
			t.Errorf("office skill %q has empty body", name)
		}
	}
}

// TestPackerSkillLoadable 验证 packer 免杀技能能被 skill.LoadDir 识别（frontmatter name/description），
// 且作为"显式授权能力"默认不自动绑定任何 agent（由「系统 → Skill」页人工勾选可见）。
func TestPackerSkillLoadable(t *testing.T) {
	root := filepath.Join("..", "skills")
	reg, err := skill.LoadDir(root)
	if err != nil {
		t.Fatalf("LoadDir(%s): %v", root, err)
	}
	var got *skill.Skill
	for _, s := range reg.List() {
		if s.Name == "packer" {
			ss := s
			got = &ss
			break
		}
	}
	if got == nil {
		t.Fatal("packer skill not loaded from skills/ (frontmatter name=packer missing?)")
	}
	if got.Description == "" {
		t.Error("packer skill description is empty")
	}
	// 关键参考文档与脚本必须存在（防止接入时漏拷）
	for _, rel := range []string{
		"SKILL.md", "scripts/build.py", "scripts/encrypt.py", "tools/sgn.exe",
		"references/evasion-methods.md", "references/anti-sandbox.md",
		"references/pe-hardening.md", "references/loader-tricks.md",
	} {
		if _, err := os.Stat(filepath.Join(root, "packer", rel)); err != nil {
			t.Errorf("packer skill missing %s: %v", rel, err)
		}
	}
}

package server

import (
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

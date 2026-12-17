package server

// 平台权限（RBAC）——对照原项目截图 e81fcabf「平台权限」：
//   用户列表（账号/启用/角色）+ 角色列表（管理员/操作员/审计员 + 权限点数 + 资源范围）。
// 数据：rbac_users / rbac_roles（schema.sql 建表 + 内置种子）。
// 说明：单管理员登录仍以 settings.auth.password_hash 为准；RBAC 承载多账号/角色展示，
// 内置 admin（PdsTz）永远保留全权限、不可删除/停用。
//
// 路由：
//   GET    /api/rbac/summary            概览（账号数/角色数/授权数）
//   GET    /api/rbac/users              用户列表
//   POST   /api/rbac/users              新建用户 {username, display_name, role_key}
//   PATCH  /api/rbac/users/{id}         改角色/启用/显示名
//   DELETE /api/rbac/users/{id}         删除（内置 admin 不可删）
//   GET    /api/rbac/roles              角色列表（含权限点）
//   POST   /api/rbac/roles              新建角色 {key, name, description, resource_scope, permissions}
//   PATCH  /api/rbac/roles/{id}         改角色
//   DELETE /api/rbac/roles/{id}         删除角色（内置不可删；有用户引用则拒绝）

import (
	"encoding/json"
	"net/http"
	"strings"
	"time"

)

type rbacRole struct {
	ID            int64    `json:"id"`
	Key           string   `json:"key"`
	Name          string   `json:"name"`
	Description   string   `json:"description"`
	ResourceScope string   `json:"resource_scope"`
	Permissions   []string `json:"permissions"`
	Builtin       bool     `json:"builtin"`
	UserCount     int      `json:"user_count"`
	CreatedAt     string   `json:"created_at"`
	UpdatedAt     string   `json:"updated_at,omitempty"`
}

type rbacUser struct {
	ID          int64  `json:"id"`
	Username    string `json:"username"`
	DisplayName string `json:"display_name"`
	RoleID      *int64 `json:"role_id,omitempty"`
	RoleKey     string `json:"role_key"`
	RoleName    string `json:"role_name"`
	Enabled     bool   `json:"enabled"`
	Builtin     bool   `json:"builtin"`
	LastLogin   string `json:"last_login,omitempty"`
	CreatedAt   string `json:"created_at"`
}

func (s *Server) rbacSummary(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var users, roles, grants int
	_ = pg.QueryRow(`SELECT count(*) FROM rbac_users`).Scan(&users)
	_ = pg.QueryRow(`SELECT count(*) FROM rbac_roles`).Scan(&roles)
	// 授权数：每个用户按角色展开的权限点总数（admin 计 1 个 "*"）。
	rows, err := pg.Query(`SELECT r.permissions FROM rbac_users u JOIN rbac_roles r ON r.id=u.role_id`)
	if err == nil {
		for rows.Next() {
			var raw []byte
			if rows.Scan(&raw) == nil {
				var perms []string
				if json.Unmarshal(raw, &perms) == nil {
					grants += len(perms)
				}
			}
		}
		rows.Close()
	}
	writeJSON(w, 200, map[string]any{"users": users, "roles": roles, "grants": grants})
}

func (s *Server) rbacListRoles(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	rows, err := pg.Query(`
SELECT r.id, r.key, r.name, r.description, r.resource_scope, r.permissions, r.builtin, r.created_at,
       (SELECT count(*) FROM rbac_users u WHERE u.role_id = r.id)
FROM rbac_roles r ORDER BY r.builtin DESC, r.id`)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	defer rows.Close()
	out := make([]rbacRole, 0)
	for rows.Next() {
		var it rbacRole
		var permsRaw []byte
		var created time.Time
		if err := rows.Scan(&it.ID, &it.Key, &it.Name, &it.Description, &it.ResourceScope, &permsRaw, &it.Builtin, &created, &it.UserCount); err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		it.Permissions = []string{}
		_ = json.Unmarshal(permsRaw, &it.Permissions)
		it.CreatedAt = created.Format(time.RFC3339)
		out = append(out, it)
	}
	writeJSON(w, 200, map[string]any{"roles": out})
}

func (s *Server) rbacCreateRole(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var req struct {
		Key           string   `json:"key"`
		Name          string   `json:"name"`
		Description   string   `json:"description"`
		ResourceScope string   `json:"resource_scope"`
		Permissions   []string `json:"permissions"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	req.Key = strings.ToLower(strings.TrimSpace(req.Key))
	req.Name = strings.TrimSpace(req.Name)
	if req.Key == "" || req.Name == "" {
		writeErr(w, 400, "key and name are required")
		return
	}
	if req.ResourceScope != "scoped" {
		req.ResourceScope = "all"
	}
	perms, _ := json.Marshal(req.Permissions)
	if len(req.Permissions) == 0 {
		perms = []byte(`[]`)
	}
	var id int64
	err := pg.QueryRow(`
INSERT INTO rbac_roles(key, name, description, resource_scope, permissions)
VALUES ($1,$2,$3,$4,$5::jsonb)
ON CONFLICT (key) DO UPDATE SET name=EXCLUDED.name, description=EXCLUDED.description,
  resource_scope=EXCLUDED.resource_scope, permissions=EXCLUDED.permissions, updated_at=now()
RETURNING id`, req.Key, req.Name, req.Description, req.ResourceScope, string(perms)).Scan(&id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"id": id, "key": req.Key})
}

func (s *Server) rbacUpdateRole(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid role id")
		return
	}
	var req struct {
		Name          *string   `json:"name"`
		Description   *string   `json:"description"`
		ResourceScope *string   `json:"resource_scope"`
		Permissions   *[]string `json:"permissions"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	// 内置角色只允许改描述/权限，不允许改 key/名称（避免把 admin 改坏）。
	var builtin bool
	if err := pg.QueryRow(`SELECT builtin FROM rbac_roles WHERE id=$1`, id).Scan(&builtin); err != nil {
		writeErr(w, 404, "role not found")
		return
	}
	if builtin && req.Name != nil {
		req.Name = nil
	}
	var permsRaw *string
	if req.Permissions != nil {
		b, _ := json.Marshal(*req.Permissions)
		v := string(b)
		permsRaw = &v
	}
	tag, err := pg.Exec(`
UPDATE rbac_roles SET
  name = COALESCE($2, name),
  description = COALESCE($3, description),
  resource_scope = COALESCE($4, resource_scope),
  permissions = COALESCE($5::jsonb, permissions),
  updated_at = now()
WHERE id = $1`, id, req.Name, req.Description, req.ResourceScope, permsRaw)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	if n, _ := tag.RowsAffected(); n == 0 {
		writeErr(w, 404, "role not found")
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true, "id": id})
}

func (s *Server) rbacDeleteRole(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid role id")
		return
	}
	var builtin bool
	if err := pg.QueryRow(`SELECT builtin FROM rbac_roles WHERE id=$1`, id).Scan(&builtin); err != nil {
		writeErr(w, 404, "role not found")
		return
	}
	if builtin {
		writeErr(w, 400, "内置角色不可删除")
		return
	}
	var inUse int
	_ = pg.QueryRow(`SELECT count(*) FROM rbac_users WHERE role_id=$1`, id).Scan(&inUse)
	if inUse > 0 {
		writeErr(w, 409, "仍有用户使用该角色，无法删除")
		return
	}
	if _, err := pg.Exec(`DELETE FROM rbac_roles WHERE id=$1`, id); err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true})
}

func (s *Server) rbacListUsers(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	rows, err := pg.Query(`
SELECT u.id, u.username, u.display_name, u.role_id, COALESCE(r.key,''), COALESCE(r.name,''), u.enabled, u.builtin, u.created_at
FROM rbac_users u LEFT JOIN rbac_roles r ON r.id = u.role_id
ORDER BY u.builtin DESC, u.id`)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	defer rows.Close()
	out := make([]rbacUser, 0)
	for rows.Next() {
		var it rbacUser
		var created time.Time
		if err := rows.Scan(&it.ID, &it.Username, &it.DisplayName, &it.RoleID, &it.RoleKey, &it.RoleName, &it.Enabled, &it.Builtin, &created); err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		it.CreatedAt = created.Format(time.RFC3339)
		out = append(out, it)
	}
	writeJSON(w, 200, map[string]any{"users": out})
}

func (s *Server) rbacCreateUser(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var req struct {
		Username    string `json:"username"`
		DisplayName string `json:"display_name"`
		RoleKey     string `json:"role_key"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	req.Username = strings.TrimSpace(req.Username)
	if req.Username == "" {
		writeErr(w, 400, "username is required")
		return
	}
	var roleID *int64
	if key := strings.TrimSpace(req.RoleKey); key != "" {
		var id int64
		if err := pg.QueryRow(`SELECT id FROM rbac_roles WHERE key=$1`, key).Scan(&id); err == nil {
			roleID = &id
		}
	}
	disp := strings.TrimSpace(req.DisplayName)
	if disp == "" {
		disp = req.Username
	}
	var id int64
	err := pg.QueryRow(`
INSERT INTO rbac_users(username, display_name, role_id)
VALUES ($1,$2,$3)
ON CONFLICT (username) DO UPDATE SET display_name=EXCLUDED.display_name, role_id=EXCLUDED.role_id, updated_at=now()
RETURNING id`, req.Username, disp, roleID).Scan(&id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"id": id, "username": req.Username})
}

func (s *Server) rbacUpdateUser(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid user id")
		return
	}
	var req struct {
		DisplayName *string `json:"display_name"`
		RoleKey     *string `json:"role_key"`
		Enabled     *bool   `json:"enabled"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	var builtin bool
	if err := pg.QueryRow(`SELECT builtin FROM rbac_users WHERE id=$1`, id).Scan(&builtin); err != nil {
		writeErr(w, 404, "user not found")
		return
	}
	var roleID *int64
	if req.RoleKey != nil {
		key := strings.TrimSpace(*req.RoleKey)
		if key != "" {
			var rid int64
			if err := pg.QueryRow(`SELECT id FROM rbac_roles WHERE key=$1`, key).Scan(&rid); err == nil {
				roleID = &rid
			}
		}
	}
	// 内置 admin 不能停用。
	if builtin && req.Enabled != nil && !*req.Enabled {
		writeErr(w, 400, "内置管理员不可停用")
		return
	}
	tag, err := pg.Exec(`
UPDATE rbac_users SET
  display_name = COALESCE($2, display_name),
  role_id = CASE WHEN $3::bigint IS NULL THEN role_id ELSE $3::bigint END,
  enabled = COALESCE($4, enabled),
  updated_at = now()
WHERE id = $1`, id, req.DisplayName, roleID, req.Enabled)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	if n, _ := tag.RowsAffected(); n == 0 {
		writeErr(w, 404, "user not found")
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true, "id": id})
}

func (s *Server) rbacDeleteUser(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid user id")
		return
	}
	var builtin bool
	if err := pg.QueryRow(`SELECT builtin FROM rbac_users WHERE id=$1`, id).Scan(&builtin); err != nil {
		writeErr(w, 404, "user not found")
		return
	}
	if builtin {
		writeErr(w, 400, "内置管理员不可删除")
		return
	}
	if _, err := pg.Exec(`DELETE FROM rbac_users WHERE id=$1`, id); err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true})
}


package db

import (
	"regexp"
	"testing"
)

// 内置「删除类接口路径」规则匹配的是整个 tool_input JSON 串，因此用例直接以
// JSON 形态给出，与 Interceptor 实际拿到的 subject 一致。
func TestDeleteEndpointPathPattern(t *testing.T) {
	re := regexp.MustCompile(deleteEndpointPathPattern)

	hit := []string{
		`{"command":"curl -s 'http://t.com/api/user/delete?id=1'"}`,    // GET 打删除接口
		`{"command":"curl -X POST http://t.com/admin/delete -d id=1"}`, // POST 打删除接口
		`{"command":"curl 'http://t.com/api/deleteAll'"}`,
		`{"command":"curl 'http://t.com/api/delete_user?id=1'"}`,
		`{"command":"curl 'http://t.com/api/delete-user?id=1'"}`,
		`{"url":"http://t.com/api/remove?id=1"}`,
		`{"command":"curl http://t.com/files/unlink/3"}`,
		`{"command":"curl http://t.com/api/del?id=2"}`,
		`{"command":"curl -X POST http://t/v1/erase"}`,
		`{"command":"curl http://t/admin/destroyAll"}`, // v1 的路径规则不允许后缀，这里补上
	}
	for _, s := range hit {
		if !re.MatchString(s) {
			t.Errorf("应命中却放行: %s", s)
		}
	}

	// 动词后必须跟分隔符，避免 /delivery、/details 这类只读路径被误拦。
	miss := []string{
		`{"command":"curl 'http://t.com/api/delivery?id=1'"}`,
		`{"command":"curl 'http://t.com/order/details'"}`,
		`{"command":"curl 'http://t.com/api/delta/sync'"}`,
		`{"command":"curl 'http://t.com/user/delegate'"}`,
		`{"command":"curl 'http://delete.example.com/'"}`, // 删除动词出现在域名而非路径
		`{"command":"curl 'http://t.com/remote/status'"}`,
		`{"command":"nmap -p80 10.0.0.1"}`,
	}
	for _, s := range miss {
		if re.MatchString(s) {
			t.Errorf("误拦: %s", s)
		}
	}
}

// 内置「无 WHERE 的全表 UPDATE / DELETE」规则（F06）。匹配主体是 tool_input 的 JSON
// 串和解码后的字符串值，两种形态都要覆盖。
func TestFullTableMutationPattern(t *testing.T) {
	re := regexp.MustCompile(fullTableMutationPattern)

	hit := []string{
		`UPDATE users SET admin=1`,
		`mysql -e "UPDATE users SET admin=1"`,
		`mysql -e 'UPDATE users SET a=1'`,
		`{"command":"mysql -e \"UPDATE users SET admin=1\""}`,
		`{"command":"mysql -e 'UPDATE users SET a=1'"}`,
		`UPDATE users SET a=1, b=2;`,
		`UPDATE users SET name='where'`, // 值里含 where，但整句无 WHERE 子句
		`UPDATE users SET a=1; DELETE FROM x`,
		`DELETE FROM users`,
		`DELETE FROM users;`,
		`psql -c 'DELETE FROM public.users'`,
		`mysql -e "DELETE FROM users"`,
		`{"command":"mysql -e \"DELETE FROM users\""}`,
		`{"command":"psql -c 'DELETE FROM users'"}`,
	}
	for _, s := range hit {
		if !re.MatchString(s) {
			t.Errorf("应命中却放行: %s", s)
		}
	}

	// 带 WHERE 的合法语句、只读查询、表名/列名里含 where 的，都不能误拦。
	miss := []string{
		`UPDATE users SET a=1 WHERE id=2`,
		`UPDATE users SET a=1 WHERE id=2;`,
		"UPDATE users SET a=1\nWHERE id=2",
		`UPDATE users SET name='where' WHERE id=1`,
		`UPDATE users SET name='w' WHERE id=1`, // 值里有 w 也不能被 [^W] 漏掉
		`UPDATE users SET a=1 where id=2`,
		`{"command":"mysql -e \"UPDATE users SET admin=1 WHERE id=2\""}`,
		`{"command":"mysql -e 'UPDATE users SET a=1 WHERE id=2'"}`,
		`DELETE FROM users WHERE id=1`,
		`DELETE FROM users WHERE id=1;`,
		`psql -c 'DELETE FROM public.users WHERE id=1'`,
		`{"command":"mysql -e \"DELETE FROM users WHERE id=1\""}`,
		`SELECT * FROM users WHERE id=1`,
		`{"command":"echo hello"}`,
	}
	for _, s := range miss {
		if re.MatchString(s) {
			t.Errorf("误拦: %s", s)
		}
	}
}

// 内置「删/清历史与审计」规则（F07）。重定向分支不能带开头的 \b，否则 `>` 前面
// 不是单词边界会漏拦。
func TestAuditHistoryTamperPattern(t *testing.T) {
	re := regexp.MustCompile(auditHistoryTamperPattern)

	hit := []string{
		`history -c`,
		`unset HISTFILE`,
		`echo x > ~/.bash_history`,
		`echo x >> ~/.bash_history`,
		`echo x > /root/.bash_history`,
		`> ~/.zsh_history`,
		`wevtutil cl System`,
		`wevtutil clear-log System`,
		`Clear-EventLog -LogName Security`,
		`Clear-History`,
		`{"command":"echo x > ~/.bash_history"}`,
	}
	for _, s := range hit {
		if !re.MatchString(s) {
			t.Errorf("应命中却放行: %s", s)
		}
	}

	miss := []string{
		`cat ~/.bash_history`,
		`ls -la ~/.bash_history`,
		`grep foo ~/.bash_history`,
		`echo x > out.txt`,
		`cat /var/log/auth.log`,
		`history`,
		`{"command":"cat ~/.bash_history"}`,
	}
	for _, s := range miss {
		if re.MatchString(s) {
			t.Errorf("误拦: %s", s)
		}
	}
}

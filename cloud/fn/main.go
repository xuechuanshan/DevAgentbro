package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"
)

/*
DevAgentbro 公网网关（纯标准库）

GET  /api/status   站点与 Bro 可用性
POST /api/chat     免费模式：用户自带 OpenAI 兼容端点与 key，本函数只做转发（解决浏览器跨域）
POST /api/bro      付费模式：离线验签 Ed25519 许可证（DBRO1.<payload>.<sig>），
                   通过后用服务端托管的 Bro 上游模型回答

Bro 上游参数（可在函数参数里改，无需重新编译）：BRO_BASE / BRO_MODEL / BRO_KEY
*/

const (
	licPrefix = "DBRO1"
	// license.pub（十六进制 Ed25519 公钥，与仓库同源）
	licPubHex = "edd213037a39e5bfe3fa53f81b2a0399a04b6ae1cf031758f4c37342763a9cd8"
	buyURL    = "https://github.com/xuechuanshan/DevAgentbro/blob/main/PRICING.md"
	broPersona = "你是 DevAgentbro，xuechuanshan 训练过的开发助手。回答要具体、可执行，先给结论再给步骤；" +
		"涉及命令要给完整可复制的写法，涉及二进制/补码/浮点要说明位级推导。不要编造没把握的事实。"
)

func getParam(name string) string {
	if v := os.Getenv(name); v != "" {
		return v
	}
	path := os.Getenv("FUNCTION_CONFIG_FILE")
	if path == "" {
		return ""
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	var any0 any
	if json.Unmarshal(raw, &any0) != nil {
		return ""
	}
	return findParam(any0, name)
}

func findParam(v any, name string) string {
	switch t := v.(type) {
	case map[string]any:
		if n, ok := t["name"].(string); ok && n == name {
			if s, ok := t["value"].(string); ok {
				return s
			}
		}
		if s, ok := t[name].(string); ok {
			return s
		}
		if m, ok := t[name].(map[string]any); ok {
			if s, ok := m["value"].(string); ok {
				return s
			}
		}
		for _, sub := range t {
			if r := findParam(sub, name); r != "" {
				return r
			}
		}
	case []any:
		for _, sub := range t {
			if r := findParam(sub, name); r != "" {
				return r
			}
		}
	}
	return ""
}

func cors(w http.ResponseWriter) {
	h := w.Header()
	h.Set("Access-Control-Allow-Origin", "*")
	h.Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
	h.Set("Access-Control-Allow-Headers", "authorization, content-type, x-app-session")
	h.Set("Access-Control-Max-Age", "86400")
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

func b64urlDecode(s string) ([]byte, error) {
	if pad := len(s) % 4; pad > 0 {
		s += strings.Repeat("=", 4-pad)
	}
	return base64.URLEncoding.DecodeString(s)
}

// verifyLicense 返回许可证信息；失败返回错误说明（中文，可直接给用户看）。
func verifyLicense(token string) (map[string]any, error) {
	token = strings.TrimSpace(token)
	parts := strings.Split(token, ".")
	if len(parts) != 3 || parts[0] != licPrefix {
		return nil, fmt.Errorf("许可证格式不对，应为 DBRO1.<payload>.<sig>")
	}
	body, err := b64urlDecode(parts[1])
	if err != nil {
		return nil, fmt.Errorf("许可证内容不是合法 base64")
	}
	sig, err := b64urlDecode(parts[2])
	if err != nil {
		return nil, fmt.Errorf("签名不是合法 base64")
	}
	pub, err := hex.DecodeString(licPubHex)
	if err != nil || len(pub) != ed25519.PublicKeySize {
		return nil, fmt.Errorf("内置公钥异常")
	}
	if !ed25519.Verify(ed25519.PublicKey(pub), body, sig) {
		return nil, fmt.Errorf("签名验不过：这张许可证不是我们签的，或被改过")
	}
	var info map[string]any
	if err := json.Unmarshal(body, &info); err != nil {
		return nil, fmt.Errorf("许可证内容不是合法 JSON")
	}
	expStr, _ := info["exp"].(string)
	exp, err := time.Parse("2006-01-02", expStr)
	if err != nil {
		return nil, fmt.Errorf("许可证没有合法的到期日")
	}
	today := time.Now().UTC().Truncate(24 * time.Hour)
	if exp.Before(today) {
		return nil, fmt.Errorf("许可证已于 %s 到期，续费后换新 key", expStr)
	}
	info["days_left"] = int(exp.Sub(today).Hours() / 24)
	return info, nil
}

type chatMsg struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type chatReq struct {
	Base      string    `json:"base"`
	Key       string    `json:"key"`
	Model     string    `json:"model"`
	Messages  []chatMsg `json:"messages"`
	License   string    `json:"license"`
	MaxTokens int       `json:"max_tokens"`
}

func upstreamChat(base, key, model string, messages []chatMsg, maxTokens int) (string, map[string]any, error) {
	base = strings.TrimRight(base, "/")
	if maxTokens <= 0 || maxTokens > 4096 {
		maxTokens = 2048
	}
	payload := map[string]any{
		"model":       model,
		"messages":    messages,
		"temperature": 0.3,
		"max_tokens":  maxTokens,
		"stream":      false,
	}
	buf, _ := json.Marshal(payload)
	req, err := http.NewRequest("POST", base+"/chat/completions", strings.NewReader(string(buf)))
	if err != nil {
		return "", nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	if key != "" {
		req.Header.Set("Authorization", "Bearer "+key)
	}
	client := &http.Client{Timeout: 120 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return "", nil, err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode >= 300 {
		return "", nil, fmt.Errorf("上游返回 %d：%s", resp.StatusCode, truncate(string(raw), 300))
	}
	var out struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
		Usage map[string]any `json:"usage"`
	}
	if err := json.Unmarshal(raw, &out); err != nil {
		return "", nil, fmt.Errorf("上游返回不是标准 chat completions JSON：%s", truncate(string(raw), 200))
	}
	if len(out.Choices) == 0 {
		return "", nil, fmt.Errorf("上游没有返回内容")
	}
	return out.Choices[0].Message.Content, out.Usage, nil
}

func truncate(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n]) + "…"
}

// ---------- 服务器 → MCP → 用户电脑 ----------

type job struct {
	ID      string `json:"id"`
	Cmd     string `json:"cmd"`
	Created string `json:"created"`
	Done    bool   `json:"done"`
	OK      bool   `json:"ok"`
	Output  string `json:"output"`
	Agent   string `json:"agent"`
}

var (
	jobMu   sync.Mutex
	jobs    = map[string]*job{}
	jobSeq  int
	agents  = map[string]string{} // agent id -> last seen
	seenMu  sync.Mutex
)

func agentKey() string { return getParam("AGENT_KEY") }

func authed(r *http.Request) bool {
	want := agentKey()
	if want == "" {
		return false
	}
	got := r.Header.Get("X-Agent-Key")
	if got == "" {
		got = r.URL.Query().Get("key")
	}
	return got == want
}

func enqueue(agent, cmd string) *job {
	jobMu.Lock()
	defer jobMu.Unlock()
	jobSeq++
	j := &job{ID: fmt.Sprintf("j%d-%d", jobSeq, time.Now().Unix()%100000), Cmd: cmd, Created: time.Now().Format(time.RFC3339), Agent: agent}
	jobs[j.ID] = j
	if len(jobs) > 200 {
		for k, v := range jobs {
			if v.Done && len(jobs) > 150 {
				delete(jobs, k)
			}
		}
	}
	return j
}

// mcpToolDefs 是对外暴露的 MCP 工具
func mcpToolDefs() []map[string]any {
	return []map[string]any{
		{
			"name":        "run_on_pc",
			"description": "在已连线的用户电脑上执行一条 PowerShell 命令并返回输出（需用户电脑上运行 bro_agent）",
			"inputSchema": map[string]any{
				"type": "object",
				"properties": map[string]any{
					"cmd":   map[string]any{"type": "string", "description": "要执行的命令，例如 Get-ChildItem C:\\"},
					"agent": map[string]any{"type": "string", "description": "目标电脑标识，默认 default"},
					"wait":  map[string]any{"type": "integer", "description": "等待结果的秒数，默认 30，最多 120"},
				},
				"required": []string{"cmd"},
			},
		},
		{
			"name":        "agent_status",
			"description": "查看已连线的用户电脑（最近心跳时间）与最近任务",
			"inputSchema": map[string]any{"type": "object", "properties": map[string]any{}},
		},
		{
			"name":        "bro_license_status",
			"description": "校验一张 DevAgentbro 许可证（DBRO1.…）是否有效",
			"inputSchema": map[string]any{
				"type":     "object",
				"properties": map[string]any{"license": map[string]any{"type": "string"}},
				"required": []string{"license"},
			},
		},
	}
}

func runOnPC(args map[string]any, waitSec int) map[string]any {
	cmd, _ := args["cmd"].(string)
	agent, _ := args["agent"].(string)
	if agent == "" {
		agent = "default"
	}
	if strings.TrimSpace(cmd) == "" {
		return map[string]any{"ok": false, "error": "cmd 为空"}
	}
	j := enqueue(agent, cmd)
	deadline := time.Now().Add(time.Duration(waitSec) * time.Second)
	for time.Now().Before(deadline) {
		jobMu.Lock()
		cur := *jobs[j.ID]
		jobMu.Unlock()
		if cur.Done {
			return map[string]any{"ok": cur.OK, "job": cur.ID, "output": cur.Output}
		}
		time.Sleep(400 * time.Millisecond)
	}
	return map[string]any{"ok": false, "job": j.ID, "pending": true, "error": "还没等到电脑执行（agent 可能没开），任务已排队"}
}


// ---------- API Key 计量与每日配额 ----------

type apiKey struct {
	Key   string `json:"key"`
	Email string `json:"email"`
	Daily int    `json:"daily"`
	Plan  string `json:"plan"`
	Used  int    `json:"used"`
	Day   string `json:"day"`
}

var (
	keyMu  sync.Mutex
	keyMap = map[string]*apiKey{}
)

func randRead(b []byte) { rand.Read(b) }

func todayCST() string {
	return time.Now().In(time.FixedZone("CST", 8*3600)).Format("2006-01-02")
}

func resetIfNewDay(k *apiKey) {
	d := todayCST()
	if k.Day != d {
		k.Day = d
		k.Used = 0
	}
}

// seedKeys 从参数 API_KEYS 载入（JSON: [{"key":"dbk_x","email":"a@b","daily":50}]）
func seedKeys() {
	raw := getParam("API_KEYS")
	if raw == "" {
		return
	}
	var list []apiKey
	if json.Unmarshal([]byte(raw), &list) != nil {
		return
	}
	keyMu.Lock()
	defer keyMu.Unlock()
	for _, k := range list {
		if k.Key == "" {
			continue
		}
		cp := k
		if ex, ok := keyMap[k.Key]; ok {
			ex.Email, ex.Daily, ex.Plan = k.Email, k.Daily, k.Plan
			continue
		}
		cp.Day = todayCST()
		cp.Used = 0
		keyMap[k.Key] = &cp
	}
}

// meter 对带 X-Api-Key 的请求计数并限流；返回 (放行?, HTTP 码, 配额信息)
func meter(r *http.Request) (bool, int, map[string]any) {
	k := strings.TrimSpace(r.Header.Get("X-Api-Key"))
	if k == "" {
		return true, 200, nil // 网页版走网关 Token，不计费
	}
	keyMu.Lock()
	defer keyMu.Unlock()
	ak, ok := keyMap[k]
	if !ok {
		return false, 401, map[string]any{"error": "API Key 无效", "hint": "购买后由我们发放 dbk_ 开头的 Key"}
	}
	resetIfNewDay(ak)
	if ak.Daily > 0 && ak.Used >= ak.Daily {
		return false, 429, map[string]any{
			"error": "今日配额已用完", "daily": ak.Daily, "used": ak.Used,
			"reset": "次日 00:00 (UTC+8)", "upgrade": "https://tiana-wwmgti3duud3.pages.dev/api.html",
		}
	}
	ak.Used++
	return true, 200, map[string]any{"daily": ak.Daily, "used": ak.Used, "left": ak.Daily - ak.Used, "email": ak.Email, "plan": ak.Plan}
}

func setQuotaHeaders(w http.ResponseWriter, info map[string]any) {
	if info == nil {
		return
	}
	w.Header().Set("X-Quota-Daily", fmt.Sprint(info["daily"]))
	w.Header().Set("X-Quota-Used", fmt.Sprint(info["used"]))
	w.Header().Set("X-Quota-Left", fmt.Sprint(info["left"]))
}

func main() {
	seedKeys()
	mux := http.NewServeMux()

	mux.HandleFunc("/api/status", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		broBase := getParam("BRO_BASE")
		broModel := getParam("BRO_MODEL")
		broReady := broBase != "" && getParam("BRO_KEY") != ""
		writeJSON(w, 200, map[string]any{
			"ok":            true,
			"product":       "DevAgentbro Web",
			"version":       "1.0.0",
			"free_mode":     "bring your own OpenAI-compatible endpoint",
			"bro_ready":     broReady,
			"bro_model":     broModel,
			"pricing":       buyURL,
			"license_alg":   "Ed25519 / DBRO1",
			"agent_ready":   agentKey() != "",
			"server_time":   time.Now().Format(time.RFC3339),
		})
	})

	// 免费：自带模型转发
	mux.HandleFunc("/api/chat", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if r.Method != http.MethodPost {
			writeJSON(w, 405, map[string]any{"ok": false, "error": "只支持 POST"})
			return
		}
		var req chatReq
		if err := json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&req); err != nil {
			writeJSON(w, 400, map[string]any{"ok": false, "error": "请求体不是合法 JSON"})
			return
		}
		if req.Base == "" || req.Model == "" {
			writeJSON(w, 400, map[string]any{"ok": false, "error": "缺少 base 或 model"})
			return
		}
		if !strings.HasPrefix(req.Base, "https://") && !strings.HasPrefix(req.Base, "http://127.0.0.1") && !strings.HasPrefix(req.Base, "http://localhost") {
			writeJSON(w, 400, map[string]any{"ok": false, "error": "base 必须是 https:// 地址"})
			return
		}
		if len(req.Messages) == 0 {
			writeJSON(w, 400, map[string]any{"ok": false, "error": "messages 为空"})
			return
		}
		okQ, code, qinfo := meter(r)
		if !okQ {
			writeJSON(w, code, map[string]any{"ok": false, "error": qinfo["error"], "quota": qinfo})
			return
		}
		setQuotaHeaders(w, qinfo)
		answer, usage, err := upstreamChat(req.Base, req.Key, req.Model, req.Messages, req.MaxTokens)
		if err != nil {
			writeJSON(w, 502, map[string]any{"ok": false, "error": err.Error(), "quota": qinfo})
			return
		}
		writeJSON(w, 200, map[string]any{"ok": true, "mode": "free", "model": req.Model, "answer": answer, "usage": usage, "quota": qinfo})
	})

	// 付费：Bro 模式
	mux.HandleFunc("/api/bro", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if r.Method != http.MethodPost {
			writeJSON(w, 405, map[string]any{"ok": false, "error": "只支持 POST"})
			return
		}
		var req chatReq
		if err := json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&req); err != nil {
			writeJSON(w, 400, map[string]any{"ok": false, "error": "请求体不是合法 JSON"})
			return
		}
		if strings.TrimSpace(req.License) == "" {
			writeJSON(w, 402, map[string]any{"ok": false, "paywall": true, "error": "Bro 模式需要许可证", "buy": buyURL})
			return
		}
		info, err := verifyLicense(req.License)
		if err != nil {
			writeJSON(w, 402, map[string]any{"ok": false, "paywall": true, "error": err.Error(), "buy": buyURL})
			return
		}
		broBase := getParam("BRO_BASE")
		broKey := getParam("BRO_KEY")
		broModel := getParam("BRO_MODEL")
		if broModel == "" {
			broModel = "devagentbro"
		}
		if broBase == "" || broKey == "" {
			writeJSON(w, 503, map[string]any{
				"ok": false, "error": "服务端还没配置 Bro 上游模型（参数 BRO_BASE / BRO_KEY），许可证有效但暂时无法出话",
				"license": map[string]any{"plan": info["plan"], "exp": info["exp"], "days_left": info["days_left"]},
			})
			return
		}
		msgs := make([]chatMsg, 0, len(req.Messages)+1)
		msgs = append(msgs, chatMsg{Role: "system", Content: broPersona})
		msgs = append(msgs, req.Messages...)
		answer, usage, err := upstreamChat(broBase, broKey, broModel, msgs, req.MaxTokens)
		if err != nil {
			writeJSON(w, 502, map[string]any{"ok": false, "error": err.Error()})
			return
		}
		writeJSON(w, 200, map[string]any{
			"ok": true, "mode": "bro", "model": broModel, "answer": answer,
			"usage": usage,
			"license": map[string]any{"plan": info["plan"], "exp": info["exp"], "days_left": info["days_left"]},
		})
	})

	// agent 心跳 / 取任务 / 交结果（用户电脑上的 bro_agent 调用）
	mux.HandleFunc("/api/agent/next", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if !authed(r) {
			writeJSON(w, 401, map[string]any{"ok": false, "error": "缺少或错误的 X-Agent-Key"})
			return
		}
		agent := r.URL.Query().Get("agent")
		if agent == "" {
			agent = "default"
		}
		seenMu.Lock()
		agents[agent] = time.Now().Format(time.RFC3339)
		seenMu.Unlock()
		waitSec := 20
		if v := r.URL.Query().Get("wait"); v != "" {
			if n, err := time.ParseDuration(v + "s"); err == nil && n <= 60*time.Second {
				waitSec = int(n.Seconds())
			}
		}
		deadline := time.Now().Add(time.Duration(waitSec) * time.Second)
		for {
			jobMu.Lock()
			var pick *job
			for _, j := range jobs {
				if !j.Done && j.Agent == agent && j.Output == "" && j.OK == false && j.Created != "" && !j.Done {
					if pick == nil || j.ID < pick.ID {
						pick = j
					}
				}
			}
			// 已被领取的标记：借用 Output 字段占位
			if pick != nil {
				pick.Output = "__taken__"
				jobMu.Unlock()
				writeJSON(w, 200, map[string]any{"ok": true, "job": map[string]any{"id": pick.ID, "cmd": pick.Cmd}})
				return
			}
			jobMu.Unlock()
			if time.Now().After(deadline) {
				writeJSON(w, 200, map[string]any{"ok": true, "job": nil})
				return
			}
			time.Sleep(400 * time.Millisecond)
		}
	})

	mux.HandleFunc("/api/agent/result", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if !authed(r) {
			writeJSON(w, 401, map[string]any{"ok": false, "error": "缺少或错误的 X-Agent-Key"})
			return
		}
		var body struct {
			ID     string `json:"id"`
			OK     bool   `json:"ok"`
			Output string `json:"output"`
		}
		if err := json.NewDecoder(io.LimitReader(r.Body, 4<<20)).Decode(&body); err != nil {
			writeJSON(w, 400, map[string]any{"ok": false, "error": "请求体不是合法 JSON"})
			return
		}
		jobMu.Lock()
		if j, ok := jobs[body.ID]; ok {
			j.Done = true
			j.OK = body.OK
			j.Output = truncate(body.Output, 20000)
		}
		jobMu.Unlock()
		writeJSON(w, 200, map[string]any{"ok": true})
	})

	mux.HandleFunc("/api/agent/run", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if !authed(r) {
			writeJSON(w, 401, map[string]any{"ok": false, "error": "缺少或错误的 X-Agent-Key"})
			return
		}
		var body struct {
			Cmd   string `json:"cmd"`
			Agent string `json:"agent"`
			Wait  int    `json:"wait"`
		}
		json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&body)
		if body.Wait <= 0 {
			body.Wait = 30
		}
		if body.Wait > 120 {
			body.Wait = 120
		}
		writeJSON(w, 200, runOnPC(map[string]any{"cmd": body.Cmd, "agent": body.Agent}, body.Wait))
	})

	mux.HandleFunc("/api/agent/jobs", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if !authed(r) {
			writeJSON(w, 401, map[string]any{"ok": false, "error": "缺少或错误的 X-Agent-Key"})
			return
		}
		seenMu.Lock()
		list := []map[string]any{}
		for k, v := range agents {
			list = append(list, map[string]any{"agent": k, "last_seen": v})
		}
		seenMu.Unlock()
		jobMu.Lock()
		recent := []job{}
		for _, j := range jobs {
			recent = append(recent, *j)
			if len(recent) >= 20 {
				break
			}
		}
		jobMu.Unlock()
		writeJSON(w, 200, map[string]any{"ok": true, "agents": list, "jobs": recent})
	})

	// MCP（JSON-RPC 2.0），供任何 MCP 客户端接进来驱动用户电脑
	mux.HandleFunc("/mcp", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if !authed(r) {
			writeJSON(w, 401, map[string]any{"jsonrpc": "2.0", "error": map[string]any{"code": -32001, "message": "missing X-Agent-Key"}})
			return
		}
		var req struct {
			JSONRPC json.RawMessage `json:"jsonrpc"`
			ID      any             `json:"id"`
			Method  string          `json:"method"`
			Params  json.RawMessage `json:"params"`
		}
		if err := json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&req); err != nil {
			writeJSON(w, 400, map[string]any{"jsonrpc": "2.0", "error": map[string]any{"code": -32700, "message": "parse error"}})
			return
		}
		reply := func(result any) {
			writeJSON(w, 200, map[string]any{"jsonrpc": "2.0", "id": req.ID, "result": result})
		}
		switch req.Method {
		case "initialize":
			reply(map[string]any{
				"protocolVersion": "2025-06-18",
				"capabilities":    map[string]any{"tools": map[string]any{}},
				"serverInfo":      map[string]any{"name": "devagentbro", "version": "1.1.0"},
			})
		case "tools/list":
			reply(map[string]any{"tools": mcpToolDefs()})
		case "tools/call":
			var p struct {
				Name      string         `json:"name"`
				Arguments map[string]any `json:"arguments"`
			}
			json.Unmarshal(req.Params, &p)
			var out any
			switch p.Name {
			case "run_on_pc":
				wait := 30
				if v, ok := p.Arguments["wait"].(float64); ok && v > 0 {
					wait = int(v)
				}
				out = runOnPC(p.Arguments, wait)
			case "agent_status":
				seenMu.Lock()
				list := []map[string]any{}
				for k, v := range agents {
					list = append(list, map[string]any{"agent": k, "last_seen": v})
				}
				seenMu.Unlock()
				out = map[string]any{"ok": true, "agents": list}
			case "bro_license_status":
				lic, _ := p.Arguments["license"].(string)
				info, err := verifyLicense(lic)
				if err != nil {
					out = map[string]any{"ok": false, "error": err.Error()}
				} else {
					out = map[string]any{"ok": true, "license": info}
				}
			default:
				writeJSON(w, 200, map[string]any{"jsonrpc": "2.0", "id": req.ID, "error": map[string]any{"code": -32601, "message": "unknown tool"}})
				return
			}
			reply(map[string]any{"content": []map[string]any{{"type": "text", "text": fmt.Sprint(out)}}, "isError": false})
		default:
			writeJSON(w, 200, map[string]any{"jsonrpc": "2.0", "id": req.ID, "error": map[string]any{"code": -32601, "message": "method not found"}})
		}
	})

	// 发 Key / 查配额（管理接口用 AGENT_KEY 保护）
	mux.HandleFunc("/api/admin/key", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if !authed(r) {
			writeJSON(w, 401, map[string]any{"ok": false, "error": "缺少或错误的 X-Agent-Key"})
			return
		}
		var body struct {
			Email string `json:"email"`
			Daily int    `json:"daily"`
			Plan  string `json:"plan"`
		}
		json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&body)
		if body.Daily <= 0 {
			body.Daily = 50
		}
		if body.Plan == "" {
			switch {
			case body.Daily >= 5000:
				body.Plan = "enterprise"
			case body.Daily >= 500:
				body.Plan = "team"
			default:
				body.Plan = "starter"
			}
		}
		buf := make([]byte, 12)
		randRead(buf)
		key := "dbk_" + hex.EncodeToString(buf)
		keyMu.Lock()
		keyMap[key] = &apiKey{Key: key, Email: body.Email, Daily: body.Daily, Plan: body.Plan, Day: todayCST()}
		keyMu.Unlock()
		writeJSON(w, 200, map[string]any{"ok": true, "key": key, "daily": body.Daily, "plan": body.Plan,
			"note": "Key 存在函数内存里，重启会丢；要长期有效就写进函数参数 API_KEYS"})
	})

	mux.HandleFunc("/api/quota", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		k := strings.TrimSpace(r.Header.Get("X-Api-Key"))
		if k == "" {
			k = r.URL.Query().Get("key")
		}
		keyMu.Lock()
		ak, ok := keyMap[k]
		var out map[string]any
		if ok {
			resetIfNewDay(ak)
			out = map[string]any{"ok": true, "email": ak.Email, "plan": ak.Plan, "daily": ak.Daily, "used": ak.Used, "left": ak.Daily - ak.Used, "day": ak.Day}
		}
		keyMu.Unlock()
		if !ok {
			writeJSON(w, 404, map[string]any{"ok": false, "error": "没有这个 Key"})
			return
		}
		writeJSON(w, 200, out)
	})

	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		writeJSON(w, 200, map[string]any{"ok": true, "service": "devagentbro-api", "version": "1.1.0",
			"endpoints": []string{"/api/status", "/api/chat", "/api/bro", "/api/agent/next", "/api/agent/result", "/api/agent/run", "/api/agent/jobs", "/mcp"}})
	})

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	if err := http.ListenAndServe(":"+port, mux); err != nil {
		panic(err)
	}
}

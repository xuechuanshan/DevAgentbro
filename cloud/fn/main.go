package main

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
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

func main() {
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
		answer, usage, err := upstreamChat(req.Base, req.Key, req.Model, req.Messages, req.MaxTokens)
		if err != nil {
			writeJSON(w, 502, map[string]any{"ok": false, "error": err.Error()})
			return
		}
		writeJSON(w, 200, map[string]any{"ok": true, "mode": "free", "model": req.Model, "answer": answer, "usage": usage})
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

	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		cors(w)
		writeJSON(w, 200, map[string]any{"ok": true, "service": "devagentbro-api", "endpoints": []string{"/api/status", "/api/chat", "/api/bro"}})
	})

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	if err := http.ListenAndServe(":"+port, mux); err != nil {
		panic(err)
	}
}

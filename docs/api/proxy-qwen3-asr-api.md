# 接口文档：Qwen3-ASR 语音识别（平台代理入口）

> 面向对接方（前端 / 安卓 / 第三方系统）· 版本 V1.3 · 更新日期 2026-12-30
>
> 整段识别接口（第 1~7 节）的响应示例、错误码、体积上限均为 **2026-12-07 对线上入口实测结果**；
> 流式识别接口（第 8 节，WebSocket）的协议与消息序列为 **2026-12-30 实测验证**，非推导。

---

## 0. 先读这一节：三个最容易踩的坑

1. **端点名是 `qwen3-asr`，中间是连字符 `-`，不是下划线。**
   写成 `/v1/proxy/qwen3_asr` 会直接 404（实测）：
   ```json
   { "code": 404, "msg": "代理服务端点不存在或已下架", "data": null }
   ```
   端点名是数据库登记的精确字符串，大小写、连字符、下划线都不通融。

2. **成败判据分两层，不能只看一个地方。**
   - **平台层错误**（鉴权失败、端点不存在）→ **HTTP 状态码恒为 200**，要看响应体里的 `code` 字段；
   - **上游识别服务的错误**（参数错、解码失败、超时）→ **HTTP 状态码非 200**，且响应体**可能是纯文本而不是 JSON**。
   所以正确写法是：先看 HTTP 状态码，再决定要不要 `JSON.parse`。

3. **不要自己传 `key_hopesen`，也不要指望自己的 query 参数能传到上游。**
   上游要求的 `key_hopesen` 由平台在转发时自动注入；平台的 `forward_query=false` 会把调用方的 query 全部丢弃（防平台凭证泄露）。**唯一需要传的是 `Authorization` 头（或 `?apikey=`）和 multipart 表单字段。**

---

## 1. 服务地址

| 项 | 值 |
|---|---|
| 协议 | HTTPS |
| Base URL | `https://szrsource.itomx.cn` |
| 接口全路径 | `https://szrsource.itomx.cn/v1/proxy/qwen3-asr` |

CORS 已放开（`allow_origins=["*"]`），浏览器可直接跨域调用。

> 本接口只提供 HTTPS 入口。页面是 https 时若改用 http 地址，浏览器会因混合内容拦截请求。
>
> 以上是**整段识别（HTTP）**的地址。**流式识别（WebSocket，端点 `qwen3-asr-recognition`）**的地址、协议与示例见**第 8 节**。

---

## 2. 这个接口是什么

Qwen3-ASR 是平台接入的第三方语音识别服务，**它自身没有鉴权**。平台把它收口到统一反向代理入口，调用方改用**平台账号级 API Key** 鉴权，由平台校验后再转发。

```
调用方
  │  POST /v1/proxy/qwen3-asr
  │  Authorization: Bearer sk-xxxxxxxx
  │  body: multipart/form-data (file, hotwords)
  ▼
平台代理层  ── 校验 API Key（不通过 → code=401）
  │           查端点表（不存在/已下架 → code=404）
  │           渲染上游地址与上游凭证（平台内部配置，不对外暴露）
  ▼
Qwen3-ASR 上游服务  ── 识别，返回 {code, data, language}
  │
  ▼
平台原样透传响应（状态码 + 响应体 + 响应头）给调用方
```

对接方**只需要知道平台这一个地址**，不需要知道上游地址，也不需要持有上游的任何凭证。

---

## 3. 接口定义

### POST /v1/proxy/qwen3-asr

整段音频转写：上传一个音频文件，返回识别文本。**一次性请求，非流式。**

| 项 | 值 |
|---|---|
| 方法 | `POST` |
| 路径 | `/v1/proxy/qwen3-asr` |
| Content-Type | `multipart/form-data` |
| 响应 Content-Type | `application/json`（成功时） |
| 鉴权 | `Authorization: Bearer sk-xxx` 或 `?apikey=sk-xxx` |

> 代理路由本身也接受 `GET / PUT / DELETE / PATCH`，但上游只实现了 `POST /v1/asr`，用其他方法会拿到上游的 405。**请只用 POST。**

### 3.1 鉴权

凭证是**平台账号级 API Key**，形如 `sk-` + 40 位十六进制。两种传法**任一命中即放行**：

| 传法 | 写法 | 说明 |
|---|---|---|
| 请求头（推荐） | `Authorization: Bearer sk-xxxxxxxx...` | 主口径，凭证不进访问日志 |
| Query 参数 | `?apikey=sk-xxxxxxxx...` | 兼容口径；**query 不会被转发给上游** |

规则细节：

- 平台先尝试 Header，再尝试 query，**任意一个有效即通过**；两个都带且 Header 无效时，query 仍有机会生效。
- 都不命中、key 不存在、key 已被停用 → 统一返回 `code=401`，**不区分原因**（防止探测）。
- ⚠️ 用 query 传 key 时，完整 URL 会落进服务端访问日志。浏览器调试可接受，**生产集成请用 Header**。

#### 如何获取 API Key

Key 由后台管理员账号签发，走 JWT 通道（与本文的 `sk-` key 是两套体系）：

```bash
# 1) 登录拿 JWT（口令可提交明文或固定盐 BCrypt 哈希）
curl -s -X POST 'https://szrsource.itomx.cn/v1/user/login' \
     -H 'Content-Type: application/json' \
     -d '{"username":"<管理员账号>","password":"<密码>"}'
# → data.access_token

# 2) 用 JWT 签发 API Key
curl -s -X POST 'https://szrsource.itomx.cn/v1/user/apikey/add' \
     -H "Authorization: Bearer <access_token>" \
     -H 'Content-Type: application/json' \
     -d '{"name":"qwen3-asr 对接"}'
# → data.api_key 就是 sk- 明文，【只在这一次响应里出现】，务必当场保存
```

管理接口（均需 JWT）：`GET /v1/user/apikey/list`、`POST /v1/user/apikey/status/{key_id}`（启用/停用）、`POST /v1/user/apikey/delete/{key_id}`。

### 3.2 请求参数

**Query 参数：无。** 不需要传 `key_hopesen`，也不需要传 `uid`（HTTP 端点的路径里没有 `{uid}` 占位符）。你传的 query 会被平台丢弃。

**Form-data 字段：**

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `file` | file | **是** | 音频文件。**必须带文件名且含扩展名**（如 `a.wav`）。缺 `file`、或该字段没有文件名，上游会 500 |
| `hotwords` | string | 否 | 热词，多个用竖线 `\|` 分隔，传**正确写法**，如 `三菱商事\|港铁\|福田口岸`。**只认 form 字段，放到 query 上会被静默忽略** |

### 3.3 成功响应

上游响应**原样透传**，不被平台的统一响应体二次包装：

```json
{
  "code": 200,
  "data": "你好，我是特区建工的智能助手，我的名字叫小特。",
  "language": "Chinese"
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | int | 成功时固定 `200`。**失败时不存在这个结构**，所以不要用它判成功 |
| `data` | string | 识别正文。静音、纯噪声、无人说话时是**空串**（正常结果，不是错误） |
| `language` | string | 自动判定的语种，英文命名：`Chinese` / `Cantonese` / `English` / `Japanese` 等；无法判定时为空串。**接口不支持指定语种** |

> 上面这条示例是 2026-12-07 用一段 121KB wav 实测的真实返回，端到端耗时约 1.2 秒。

### 3.4 失败响应

**没有统一错误体**，必须按来源分支处理：

#### 平台层（HTTP 状态码恒为 200，看 body 的 `code`）

| 情况 | 响应体 |
|---|---|
| 未带凭证 / key 无效 / key 已停用 | `{"code":401,"msg":"Not authenticated","data":null}` |
| 端点名写错（如下划线写法）/ 端点被下架 / 端点被删除 | `{"code":404,"msg":"代理服务端点不存在或已下架","data":null}` |

#### 上游层（HTTP 状态码非 200，透传上游结果）

| 情况 | HTTP | 响应体 |
|---|---|---|
| 缺 `file`、`file` 无文件名、请求体不是 multipart、音频解码失败、识别异常 | `500` | 纯文本 `Internal Server Error` |
| 上游服务连不上 | `502` | 纯文本错误描述（**不保证是 JSON**） |
| 上游响应超时（代理层读超时 60 秒） | `504` | `{"detail":"Gateway Timeout"}` |
| 请求体超过网关限制 | `413` | nginx 的 HTML 错误页 |

> ⚠️ **500 / 502 时 `response.json()` 会直接抛错。** 务必先判 `resp.ok`（或 `status === 200`）再解析 JSON。

---

## 4. 音频要求

| 项 | 要求 |
|---|---|
| 容器格式 | 推荐 wav；mp3 / flac / ogg 等常见格式均可解析。`m4a`/AAC 取决于上游解码器，**未验证**，失败表现为 500 |
| 采样率 / 声道 | 不限，上游自动重采样并合并为单声道 |
| 最短时长 | 不要低于 0.5 秒 |
| 建议时长 | **单段控制在 30 秒内**。单次返回文本有长度上限（约 60~80 个汉字），超出会被截断 |
| 超长音频 | 上游会自动分段识别再拼接，不报错，但叠加长度上限后结果可能缺字。长录音请先切分再多次调用 |
| 体积上限 | 网关实测：**≤100MB 可通过，150MB 返回 413**。建议单文件控制在 100MB 以内 |
| 前置条件 | 音频里要有清晰人声；纯静音返回空文本 |

---

## 5. 调用示例

### 5.1 cURL

```bash
API_KEY="sk-你的明文key"

curl -s -X POST 'https://szrsource.itomx.cn/v1/proxy/qwen3-asr' \
     -H "Authorization: Bearer ${API_KEY}" \
     -F 'file=@./test.wav;type=audio/wav' \
     -F 'hotwords=三菱商事|港铁'
```

### 5.2 JavaScript / 浏览器

```js
const BASE = "https://szrsource.itomx.cn";

async function recognize(file, apiKey, hotwords = "") {
  if (!file || !/\.[0-9a-z]+$/i.test(file.name)) {
    throw new Error("音频文件无效或缺少扩展名");
  }

  const fd = new FormData();
  fd.append("file", file, file.name);          // 第三个参数保证带文件名
  if (hotwords) fd.append("hotwords", hotwords);

  const resp = await fetch(`${BASE}/v1/proxy/qwen3-asr`, {
    method: "POST",
    headers: { Authorization: `Bearer ${apiKey}` },
    body: fd,
  });

  // 先判 HTTP 状态码：500/502 的响应体是纯文本，直接 parse 会抛错
  if (!resp.ok) throw new Error(`识别请求失败：HTTP ${resp.status}`);

  const j = await resp.json();
  // 平台层错误（401/404）也是 HTTP 200，要再判一次 code
  if (j.code !== 200) throw new Error(`平台错误 ${j.code}: ${j.msg}`);

  return { text: j.data ?? "", language: j.language ?? "" };
}
```

### 5.3 Python

```python
import httpx

BASE = "https://szrsource.itomx.cn"

def recognize(path: str, api_key: str, hotwords: str = "", timeout: float = 90.0) -> dict:
    with open(path, "rb") as f:
        files = {"file": ("audio.wav", f, "audio/wav")}   # 文件名必须带扩展名
        data = {"hotwords": hotwords} if hotwords else {}
        resp = httpx.post(
            f"{BASE}/v1/proxy/qwen3-asr",
            headers={"Authorization": f"Bearer {api_key}"},
            files=files, data=data, timeout=timeout,
        )
    resp.raise_for_status()          # 500/502 会在这里抛，且不会去解析 JSON
    j = resp.json()
    if j.get("code") != 200:
        raise RuntimeError(f"平台错误 {j.get('code')}: {j.get('msg')}")
    return {"text": j.get("data") or "", "language": j.get("language") or ""}
```

### 5.4 Android / Kotlin（OkHttp）

```kotlin
private val CLIENT = OkHttpClient.Builder()
    .connectTimeout(15, TimeUnit.SECONDS)
    .readTimeout(90, TimeUnit.SECONDS)   // 上游排队时响应会明显变慢
    .writeTimeout(90, TimeUnit.SECONDS)
    .build()

fun recognize(file: File, apiKey: String, hotwords: String = ""): Pair<String, String> {
    val body = MultipartBody.Builder()
        .setType(MultipartBody.FORM)
        // 注意：文件名带扩展名，否则上游 500
        .addFormDataPart("file", file.name,
            file.asRequestBody("audio/wav".toMediaTypeOrNull()))
        .apply { if (hotwords.isNotBlank()) addFormDataPart("hotwords", hotwords) }
        .build()

    val req = Request.Builder()
        .url("https://szrsource.itomx.cn/v1/proxy/qwen3-asr")
        .header("Authorization", "Bearer $apiKey")
        .post(body)
        .build()

    CLIENT.newCall(req).execute().use { resp ->
        val raw = resp.body?.string().orEmpty()
        // 上游 5xx 时 raw 是纯文本，不能直接当 JSON 解
        if (!resp.isSuccessful) error("识别失败 HTTP ${resp.code}: ${raw.take(120)}")
        val obj = org.json.JSONObject(raw)
        if (obj.optInt("code") != 200) error("平台错误 ${obj.optInt("code")}")
        return obj.optString("data") to obj.optString("language")
    }
}
```

---

## 6. 推荐的判定顺序

```
发请求
  ├─ HTTP 413            → 文件太大，提示用户压缩或切分（网关体积限制）
  ├─ HTTP 500            → 上游拒绝：检查 file 是否带文件名/扩展名、音频是否可解码
  ├─ HTTP 502 / 504      → 上游不可用或超时，可重试（最多 2 次，间隔退避）
  ├─ HTTP 200 + code=401 → API Key 无效或已停用，提示重新获取
  ├─ HTTP 200 + code=404 → 端点名写错或端点已下架，检查 URL 拼写（连字符！）
  └─ HTTP 200 + code=200 → 成功
        ├─ data 非空 → 展示识别结果
        └─ data 为空 → 提示"未识别到有效语音"（正常情况，不要当错误）
```

---

## 7. 注意事项与已知坑

1. **端点名区分连字符与下划线**：`qwen3-asr` ✅ / `qwen3_asr` ❌（404）。这是本文档第 0 节的第一坑。
2. **判成功要两步**：先 HTTP 状态码，再 body 的 `code`。平台层错误永远是 HTTP 200。
3. **5xx 的响应体不保证是 JSON**（500 是纯文本、502 是纯文本、504 才是 JSON）。解析前必须判状态码。
4. **`hotwords` 只认 form 字段**，写到 query 上不报错但完全不生效（query 会被平台丢弃）。它做的是音近纠错，阈值偏宽松，可能把正确的相近发音词替换掉，词表要精挑。
5. **返回文本可能被截断**：单段超过约 60~80 个汉字时结尾会丢。长音频请前端切段后多次调用。
6. **空文本是正常结果**：静音、纯噪声都返回 `data: ""`，按"未识别到有效语音"提示。
7. **并发会被排队**：多请求同时到达时响应时间明显上升但不报错。建议客户端设 60~90 秒超时，失败最多重试 2 次，避免连点造成排队雪崩。
8. **API Key 是敏感信息**：不要写死在前端代码、不要进日志、不要带进崩溃上报。泄露后由管理员在 `/v1/user/apikey/status/{id}` 停用即可失效。
9. **平台不会把你的 query 带给上游**，但**会原样转发你的请求头**——包括 `Authorization`。也就是说你的平台 API Key 会一并送到第三方 ASR 服务。若在意这一点，可改用 `?apikey=` 传凭证（query 不透传），或联系后端在 HTTP 通道补一次请求头清洗（WebSocket 通道已做，HTTP 通道尚未做）。
10. **不要试图绕过平台直连上游**：上游识别服务自身没有鉴权，平台把它收口到本文这一个入口，正是为了统一鉴权与访问控制。请只使用本文档给出的地址，也不要向他人索要上游地址。
11. **同一上游还有一个流式 WebSocket 端点** `qwen3-asr-recognition`（`/v1/proxy/qwen3-asr-recognition`），适用于实时边说边出字的场景，**详见第 8 节**（协议、消息类型、入口可用性均不同，勿按本文 HTTP 口径对接）。

---

## 8. 流式识别接口（WebSocket）：qwen3-asr-recognition

> 边说边出字的实时识别，适用于语音交互 / 语音助手 / 实时字幕场景。
> 本节协议于 2026-12-30 对真实链路实测验证（含完整消息序列、断句行为、握手拒绝行为），非推导。

### 8.1 与整段识别的区别

| | 整段识别（第 1~7 节） | 流式识别（本节） |
|---|---|---|
| 端点名 | `qwen3-asr` | `qwen3-asr-recognition` |
| 协议 | HTTP POST multipart | WebSocket |
| 输入 | 整个音频文件一次性上传 | 说话过程持续推 PCM 帧 |
| 输出 | 结束后一次性返回全文 | 边说边出中间结果，每句给最终结果 |
| 热词 | 支持（`hotwords` form 字段） | **不支持** |
| 时长 | 单段建议 ≤30 秒 | 单连接可连续对话，无总时长限制 |

两个端点共用**同一套平台 API Key** 鉴权，都由平台反向代理到同一 Qwen3-ASR 上游。

### 8.2 服务地址

| 入口 | 地址 | 现状（2026-12-30 实测） |
|---|---|---|
| 外网直连后端（明文） | `ws://113.108.106.173:8852/v1/proxy/qwen3-asr-recognition` | ✅ **可用**（公网 IP 直连后端 8852，无中间转发层；实测假 key 握手 → 403 鉴权拒绝，链路正常）。⚠️ `ws://` 为明文传输（apikey 与音频不加密），适合安卓/服务端等非浏览器客户端；浏览器页面处于 https 时会被混合内容拦截，请使用下行 wss 入口 |
| 外网正式 WSS 入口（加密） | `wss://szrsource.itomx.cn/v1/proxy/qwen3-asr-recognition` | ✅ **可用**（2026-12-30 用临时 Key 全链路实测：握手成功，`vad_start/chunk/vad_stop/transcription` 完整返回，最终识别为中文；无 Key 握手返回 403 属正常鉴权拒绝）。浏览器 https 页面可直接使用，推荐加密入口 |
| 内网入口（经 8842） | `ws://192.168.1.52:8842/v1/proxy/qwen3-asr-recognition` | ✅ 可用（2026-12-30 补配 Upgrade 透传后实测；**仅限内网**，勿下发给外部对接方） |
| 内网联调入口（直连后端） | `ws://192.168.1.52:8852/v1/proxy/qwen3-asr-recognition` | ✅ 可用（**仅限内网**，勿下发给外部对接方） |
| 本地开发 | `ws://127.0.0.1:8852/v1/proxy/qwen3-asr-recognition` | ✅ 本地起 `run.py` 后可用 |

> 平台自带浏览器测试页 `static/proxy_ws_test.html`（随后端 `/static/` 路径访问，如 `http://192.168.1.52:8852/static/proxy_ws_test.html`），提供「连接 → 说话 → 看结果」的完整界面，可快速验证链路。
> 本机麦克风联调脚本见 [8.8 节](#88-本机联调麦克风实时测试脚本)。

### 8.3 鉴权与连接

凭证与整段识别**完全同一套**平台 API Key（`sk-` + 40 位十六进制，获取方式见 3.1 节），两种传法任一命中即放行：

| 传法 | 写法 | 说明 |
|---|---|---|
| Query 参数（浏览器必用） | `?apikey=sk-xxxxxxxx...` | 浏览器原生 WebSocket 握手**带不了自定义 Header**，这是浏览器场景唯一传法 |
| 请求头（非浏览器客户端） | `Authorization: Bearer sk-xxxxxxxx...` | 生产集成推荐，凭证不进访问日志 |

- 可选 `&uid=xxx`：作为上游会话标识（缺省用 key 归属者名）。
- 与 HTTP 接口一致，`forward_query=false`：你传的 query（含 `apikey`/`uid`）**不会**转发给上游；WS 通道也不转发任何客户端请求头，**平台 key 不会泄露给上游**。
- ⚠️ 用 query 传 key 时完整 URL 会落进服务端访问日志，浏览器调试可接受，高敏环境请用 Header。

**握手被拒的行为（与 HTTP 接口最大的不同）**：端点不存在/已下架、key 无效/已停用，平台都在 **accept 之前直接关闭连接**，表现为：

| 客户端 | 看到的现象 |
|---|---|
| 浏览器 | `onclose` 事件 `code=1006`（异常关闭，无 reason） |
| Python websockets | 抛 `InvalidStatus: server rejected WebSocket connection: HTTP 403` |
| 任意 HTTP 工具模拟握手 | `HTTP 403`，无响应体 |

两种失败原因**不可区分**（防探测）。也就是说：WS 入口没有「HTTP 200 + body code」那套双层判断——**握手成功即代表鉴权与端点都正常**，握手失败就一定是上表原因之一。

### 8.4 消息协议

#### 时序总览

```
客户端                                平台代理                      上游 Qwen3-ASR
  │  ① WS 握手 ?apikey=sk-xxx  ──────▶ 鉴权/查端点 ──渲染上游路径──▶  /recognition?uid=..&token=..
  │  ② 首帧：JSON 配置文本     ──────▶ 透传            ─────────────▶
  │  ③ 持续：二进制 PCM 帧     ──────▶ 透传            ─────────────▶  VAD 断句 + 流式识别
  │  ④ ◀── JSON 事件文本帧     ◀────── 透传 ◀───────────  heartBeat / vad_start / chunk /
  │                                                        vad_stop / transcription / error
  │  （③④ 循环：一句结束后可直接说下一句，连接保持）
```

#### ① 首帧必须是 JSON 配置（文本帧，强制）

连接建立后**第一条消息必须是 JSON 配置**，否则上游解析失败直接断开。字段：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `vad_max_thre` | number | 0.9 | VAD 语音置信度上阈值，高于判为说话 |
| `vad_min_thre` | number | 0.65 | 下阈值，低于判为静音；两者之间维持前一状态 |
| `silence_threshold_ms` | number | 2200 | 说话结束后静音多少毫秒判为一句说完（触发 `vad_stop` + `transcription`） |
| `language` | string\|null | null | null=自动判定；可指定 `Chinese` / `Cantonese` / `English` / `Japanese`，其它值按未指定处理 |
| `use_aed` | bool | false | 预留字段，当前无实际效果 |

#### ② 音频帧：二进制裸 PCM

| 项 | 要求 |
|---|---|
| 格式 | **16kHz / 16bit / 单声道 / 小端原始 PCM**（无 wav 头、无压缩、无封装） |
| 其它采样率/声道 | 客户端自行重采样、混缩后再发 |
| 帧长 | 任意（上游内部会重切为 10ms 小帧）；**建议 32ms/帧 = 512 样本 = 1024 字节** |
| 发送速率 | 按实时速率发送（麦克风天然实时；文件灌入建议 sleep 到实时速率） |
| 文本消息 | 配置帧之后**不要再发任何文本消息**（上游只按二进制帧收音频） |

#### ③ 服务端事件（全部是 JSON 文本帧）

2026-12-30 实测的完整消息序列（说一句话）：`vad_start → chunk×N →（可能夹杂 heartBeat）→ vad_stop → transcription`。

| type | 出现时机 | 关键字段 | 处理建议 |
|---|---|---|---|
| `heartBeat` | 约每 5 秒一条，全程 | `text="心跳信息无需理会"` | 忽略；可当连接活性信号 |
| `vad_start` | VAD 检测到开始说话 | `text="开始监听"` | UI 进入「聆听中」状态 |
| `chunk` | 说话过程中识别文本有更新时 | `text`=**当前句累计全文**；`language` 恒为空串；另有 `latency_ms`、`chunk_count` | 用 `text` **整体替换**中间结果展示 |
| `vad_stop` | 句尾静音满 `silence_threshold_ms` | `text="停止监听"` | UI 进入「收尾中」，final 紧随其后 |
| `transcription` | 本句识别完成 | `text`=整句最终文本；`language`=实际语种（如 `Chinese`）；`total_chunks`、`duration` | 展示最终结果；**连接不断，可继续说下一句** |
| `error` | 异常（如并发满） | `text`=原因（如 `resource busy, max 5 concurrent sessions reached...`） | 提示原因，退避后重连；服务端随后会关闭连接 |

> ⚠️ **三个最容易接错的点**：
> 1. `chunk.text` 是**累计全文**不是增量——展示要「替换」，追加会重复拼接；
> 2. `vad_start` / `vad_stop` / `heartBeat` 的 `text` 是**固定提示语**，不是识别结果——只有 `chunk` 和 `transcription` 的 `text` 才是识别内容；
> 3. `chunk.language` 恒为空串，语种以 `transcription.language` 为准。

### 8.5 关键行为与限制

1. **连续会话**：`transcription` 之后连接不关闭，直接说下一句会开启新一轮 `vad_start → … → transcription`。会话状态不跨连接保留，重连后从头开始。
2. **断句依赖静音**：说完需要静默约 `silence_threshold_ms`（默认 2200ms）才触发 final。纯静音期间**不会有任何消息**（只有心跳），不要把「长时间无消息」当断开。
3. **并发上限**：上游默认最多 5 个并发会话，超出时收到 `error` 消息后被关闭（平台侧可调，以实际表现为准）。
4. **不支持热词**：需要音近纠错（热词）请改用第 3 节 HTTP 接口。
5. **超长连说**：长时间不分句的连续语音，final 文本仍可能受单次输出长度限制而截断；建议句间自然停顿，让 VAD 正常断句。
6. **首帧配置强制**：不发 JSON 配置直接推二进制帧，连接会被上游断开。
7. **静音/噪声**：不会返回空 final（与 HTTP 接口不同）——没有语音就没有 `transcription`，属正常现象。

### 8.6 错误处理与推荐判定顺序

```
发起 WS 连接
  ├─ 握手失败（浏览器 1006 / 客户端 HTTP 403）
  │     → key 未提供/无效/已停用 / 端点名写错（连字符！）/ 端点下架；正式 wss 入口无 key 时 403 也是正常鉴权拒绝
  ├─ 连接成功
  │     ├─ 收到 type=error（resource busy...）→ 上游并发满，退避几秒后重连
  │     ├─ 心跳（~5s/条）持续到达 → 连接活着；纯静音无其它消息属正常
  │     └─ 心跳也停止 / 连接被关闭 → 视为断线，客户端重连
  └─ 正常会话循环
        ├─ vad_start     → UI「聆听中」
        ├─ chunk         → 中间结果（累计全文，替换展示）
        ├─ vad_stop      → UI「收尾中」
        └─ transcription → 展示 final + language；继续说下一句
```

### 8.7 调用示例

#### Python（websockets）

```python
import asyncio, json, wave
import websockets

# 正式加密入口（2026-12-30 全链路实测可用）；非浏览器客户端推荐用 Header 传 key
API_KEY = "sk-你的key"
URL = "wss://szrsource.itomx.cn/v1/proxy/qwen3-asr-recognition"

async def main():
    async with websockets.connect(
        URL, max_size=None,
        additional_headers={"Authorization": f"Bearer {API_KEY}"}
    ) as ws:
        # ① 首帧必须发 JSON 配置
        await ws.send(json.dumps({
            "vad_max_thre": 0.9, "vad_min_thre": 0.65,
            "silence_threshold_ms": 2200, "language": None,
        }))

        # ② 按实时速率推 16kHz/16bit/mono 裸 PCM（示例：读 wav 文件灌入；
        #    注意音频末尾要留 1~2 秒静音，否则 VAD 不断句、等不到 transcription）
        with wave.open("a.wav", "rb") as wf:
            pcm = wf.readframes(wf.getnframes())

        async def sender():
            for off in range(0, len(pcm), 1024):        # 1024B = 512 样本 = 32ms/帧
                await ws.send(pcm[off:off + 1024])
                await asyncio.sleep(0.032)

        # ③ 接收事件
        async def receiver():
            async for msg in ws:
                m = json.loads(msg)
                t = m.get("type")
                if t == "chunk":
                    print("中间结果(累计全文):", m["text"])
                elif t == "transcription":
                    print("最终结果:", m["text"], f"({m.get('language')})")
                    return

        await asyncio.gather(sender(), receiver())

asyncio.run(main())
```

#### JavaScript（浏览器）

```js
// 正式加密入口：浏览器 https 页面可直接使用；浏览器 WebSocket 只能通过 query 传 apikey
const ws = new WebSocket(
  "wss://szrsource.itomx.cn/v1/proxy/qwen3-asr-recognition?apikey=" + encodeURIComponent(API_KEY));

ws.onopen = () => ws.send(JSON.stringify({
  vad_max_thre: 0.9, vad_min_thre: 0.65, silence_threshold_ms: 2200, language: null }));

ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.type === "chunk")         partialEl.textContent = m.text;        // 累计全文：替换展示
  if (m.type === "transcription") finalEl.textContent   = m.text;        // 每句最终结果
  // heartBeat / vad_start / vad_stop 的 text 是固定提示语，不要当识别结果展示
};

// 音频：麦克风采集 → 重采样 16kHz Int16 单声道 → 每 32ms（512 样本 / 1024 字节）
// ws.send(arrayBuffer)。完整可运行实现见平台自带 static/proxy_ws_test.html
```

### 8.8 本机联调：麦克风实时测试脚本

平台仓库 `test/stream_asr_mic_demo.py`：系统默认麦克风 → 平台流式代理 → 终端实时刷新中间/最终结果，
句始/句终用喇叭短音提示（`--mute` 关闭）。只依赖 PulseAudio 命令行工具（`parec`/`paplay`，
Ubuntu 安装：`sudo apt install pulseaudio-utils`）与环境里已有的 Python 包（websockets / numpy）。

```bash
# 平台代理（默认内网联调入口 ws://192.168.1.52:8852；key 可用 --key / 环境变量 ASR_API_KEY / 交互暗输）
python3 test/stream_asr_mic_demo.py --key sk-xxx

# 指定其它环境（本地后端等）
python3 test/stream_asr_mic_demo.py --base ws://127.0.0.1:8852 --key sk-xxx

# 直连上游模式（绕过平台鉴权，用于分辨问题在平台链路还是麦克风链路；仅内部排查）
python3 test/stream_asr_mic_demo.py --direct

# 用音频文件替代麦克风（无麦克风环境 / 可复现测试）
python3 test/stream_asr_mic_demo.py --direct --file test/sample_xinlingjitang_16k.wav

# 列出可用麦克风源
python3 test/stream_asr_mic_demo.py --devices
```

运行后直接说话即可：终端实时显示 `chunk` 中间结果（同行刷新），停顿约 2.2 秒后输出最终句并响提示音，可继续说下一句；`Ctrl+C` 退出并汇总。

---

## 9. 变更记录

> 变更记录保留历史状态；当前入口可用性以第 8.2 节为准。

| 日期 | 变更 |
|---|---|
| 2026-12-03 | 代理鉴权口径修正：Header 与 `?apikey=` 任一命中即放行（此前 query 绝对优先会顶掉合法 Bearer 导致误判 401） |
| 2026-12-07 | 首次输出本接口文档。实测确认：端点名为连字符 `qwen3-asr`、平台层错误恒 HTTP 200、上游 5xx 响应体为纯文本、网关体积上限介于 100MB~150MB、HTTP 通道会向原样转发 `Authorization` 头 |
| 2026-12-07 | 按对接范围收敛：只保留外网 HTTPS 入口，移除内网直连地址与上游内网地址等内部拓扑信息 |
| 2026-12-30 | 新增第 8 节：流式识别接口（WebSocket，`qwen3-asr-recognition`）完整协议说明，消息序列经 2026-12-30 实测验证；实测外网 wss 入口暂因网关未透传升级头不可用（内网 8852 直连可用）；新增本机麦克风联调脚本 `test/stream_asr_mic_demo.py` |
| 2026-12-30 | 1.52 的 8842 nginx（`/etc/nginx/conf.d/android_admin_8842.conf`）补配 `proxy_set_header Upgrade/Connection` WebSocket 透传（改动前备份为 `.bak_20261230`，`nginx -t` 通过后 reload），内网 `ws://192.168.1.52:8842` 入口实测可用；外网 wss 剩余拦截点定位为公网网关（39.108.113.20，nginx/1.30.0），需网关层补配 |
| 2026-12-30 | 流式接口外网正式入口改为 `ws://113.108.106.173:8852`（公网 IP 直连后端 8852，假 key 握手 403 实测验证可用）；`wss://szrsource.itomx.cn` 仍因公网网关未透传 Upgrade 头不可用，作为浏览器 https 页面的加密入口待网关补配 |
| 2026-12-30 | 正式 `wss://szrsource.itomx.cn/v1/proxy/qwen3-asr-recognition` 经临时 Key 全链路实测可用：握手成功并返回中文 `transcription`；无 key 握手 403 为正常鉴权拒绝，测试 key 已软删 |
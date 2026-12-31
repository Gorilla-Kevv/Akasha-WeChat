# Akasha-WeChat

> 让微信小号自动接入 LLM 大模型、用自定义人格回复消息的桥接器。

一条完整链路：**桌面微信(小号) ←读→ CipherTalk ──SSE──→ 本桥接器 ──OneBot v11──→ AstrBot ──→ LLM**，AstrBot 生成回复后，桥接器再通过 UIA 把回复发回微信。

---

## 我们做了什么

原方案依赖的 [WeFlow](https://weflow.top) 已停止维护（作者删库）。我们把微信数据源替换成 **CipherTalk**，并自己补齐了整条链路，做了如下桥接与改良。

### 桥接

- **给 CipherTalk 写了 WeFlow 兼容的 SSE 适配器**（`electron/services/weflowCompat.ts`）：在 `127.0.0.1:5031` 提供两个接口——
  - `GET /api/v1/push/messages`：SSE 实时推送新消息；
  - `GET /api/v1/messages`：健康检查（返回 200）。
  它监听 CipherTalk 的数据库变更事件（`chatService.on('dbChange')`），用时间戳游标做增量，只推新消息、跳过自己发出去的消息，推出来的字段与原 WeFlow 完全一致。
- **桥接器以 OneBot v11 反向 WebSocket 客户端**连接 AstrBot 的 aiocqhttp 服务端，把微信消息转成 OneBot 事件推给 AstrBot；AstrBot 生成回复后回调 `send_msg`，桥接器再通过 **UIA（Win32 hwnd + SendKeys）** 把回复发回微信。

### 改良

- **实时推送**：用 SSE 替代 MCP 轮询，消息秒级送达，无轮询延迟、无风控。
- **模型泄漏过滤**：发微信前剥掉模型带出的内部标记——`</think>`、`tool_code:`、`<|begin_of_box|>`、`<arg_key>`、`<arg_value>` 等，避免把思考过程 / 工具调用发给对方。
- **启动预检**（`preflight.py`）：依次检查 config.json、消息源、AstrBot、桌面微信，逐项给出明确的 ✅/❌ 提示。
- **单实例保护**：按 Web 面板端口是否被占用判断是否已有实例（比 PID 判断可靠，避免 PID 复用误判）。
- **断线重连 + 健康检查**：启动时最多等 30 秒等 SSE 就绪；SSE / CipherTalk 断开后 10 秒自动重连。
- **UIA 发送稳定化**：走纯 Win32 窗口句柄 + SendKeys，规避 UIA COM 跨线程崩溃；切换联系人一次、发送一次，避免重复发送。
- **消息缓冲合并 / 图片@暂存关联 / 多层自回复防护**。
- **中文控制台**：`start.bat` 内置 `chcp 65001` + CRLF，避免乱码和 `此时不应有 &&`。
- **CipherTalk 侧禁用强制自动更新**，保住 SSE 补丁不被升级覆盖。

---

## 架构

```
桌面微信(小号)
   ▲  读取聊天记录
   ▼
CipherTalk(补丁版，内置 WeFlow 兼容 SSE)
   │  SSE 实时推送    http://127.0.0.1:5031/api/v1/push/messages
   ▼
Akasha 桥接器(Python)
   │  Web 控制面板    http://127.0.0.1:8766
   │  OneBot v11 反向 WebSocket ────────────────▶  AstrBot(aiocqhttp)
   │                                              ws://127.0.0.1:11229/ws
   │  (AstrBot 回调 send_msg)
   └──▶ UIA 发回微信
```

---

## 前置条件

| 依赖 | 说明 |
|------|------|
| Windows | 需要桌面微信（回复靠 UIA 操作微信窗口） |
| CipherTalk（补丁版） | 已登录小号，内置 WeFlow 兼容 SSE 适配器 |
| Python 3.10+ | 运行桥接器 |
| [AstrBot](https://github.com/AstrBotDevs/AstrBot) | 已部署，启用 OneBot v11（aiocqhttp）适配器 |

---

## 本地化配置（详细步骤）

### 第 1 步：准备 CipherTalk 补丁版

桥接器靠 CipherTalk 读取微信数据，所以需要「内置 SSE 适配器」的 CipherTalk：

1. 获取带补丁的 CipherTalk（源码见配套仓库 `https://github.com/Gorilla-Kevv/ciphertalk_open`，构建后运行 `release/win-unpacked/`；或直接使用已打包好的「CipherTalk补丁版」目录）。
2. **双击启动**（命令行方式启动会触发 EPIPE 弹窗），登录小号微信。
3. 看日志确认 SSE 服务已启动，出现 `[WeflowCompat] SSE 服务已启动 http://127.0.0.1:5031` 即为成功。

> 默认监听 `127.0.0.1:5031`、无鉴权。如需改端口 / 加 token，在 CipherTalk 的配置里设 `weflowCompatPort` / `weflowCompatToken`（或用环境变量 `CIPHERTALK_WEFLOW_PORT` / `CIPHERTALK_WEFLOW_TOKEN`）。若设了 token，下面第 4 步的 `access_token` 要填成一致的值。

### 第 2 步：配置 AstrBot 的 OneBot 适配器

1. 打开 AstrBot WebUI（默认 `http://127.0.0.1:6185`）→「机器人 / 平台」→ 创建新机器人。
2. 消息平台类别选 **OneBot v11**（aiocqhttp 适配器）。
3. 反向 WebSocket 端口填 **11229**，其余默认，保存并开启该机器人。
4. 顺便在 AstrBot 里配好：默认模型（LLM 服务商）、人格（system prompt）、长期记忆——这些决定「小号用什么人格回复」。

> 若 AstrBot 跑在 Docker 里，需把端口映射到宿主机：`-p 11229:11229`。

### 第 3 步：安装桥接依赖

```bash
cd wechat-weflow-bridge-ob11
pip install -r requirements.txt
```

### 第 4 步：写 config.json

```bash
copy config.example.json config.json
```

然后用任意编辑器打开 `config.json` 填写（字段含义见下文「config.json 字段详解」）。最小可跑配置：

```jsonc
{
    "source": "weflow",                              // 消息来源，见「消息来源两种模式」
    "weflow_base_url": "http://127.0.0.1:5031",      // CipherTalk 补丁的 SSE 地址
    "access_token": "akasha",                        // 与 CipherTalk 侧 weflowCompatToken 一致；未设 token 则填任意非空

    "bot_nicknames": ["你的机器人微信昵称"],            // 群聊 @ 检测用，务必改成真实昵称
    "bot_wxid": "机器人自己的wxid_xxx",                // 防自回复，可选

    "astrbot_ob_url": "ws://127.0.0.1:11229/ws"      // AstrBot aiocqhttp 反向 WebSocket
}
```

### 第 5 步：启动

Windows 下推荐**双击 `start.bat`**（自动定位 Python、检查版本、补全配置、装依赖、跑预检、启动）。

或手动：

```bash
python main.py
```

启动后：
- 命令行会先跑**预检**，逐项显示 config / 消息源 / AstrBot / 桌面微信 是否就绪；
- Web 控制面板：**http://127.0.0.1:8766**，可在线改配置、启停、看日志。

---

## config.json 字段详解

| 字段 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `source` | 否 | `"weflow"` | 消息来源：`"weflow"`（SSE 实时，推荐）或 `"ciphertalk"`（MCP 轮询兜底） |
| `weflow_base_url` | weflow 模式必填 | `http://127.0.0.1:5031` | WeFlow 兼容 SSE 地址（即 CipherTalk 补丁的 SSE 端口） |
| `access_token` | weflow 模式必填 | — | 鉴权 token，与 CipherTalk 侧 `weflowCompatToken` 一致；未设 token 就填任意非空 |
| `ciphertalk_mcp_url` | ciphertalk 模式 | `http://127.0.0.1:5032` | CipherTalk MCP 代理地址 |
| `ciphertalk_mcp_token` | ciphertalk 模式 | 空 | CipherTalk MCP 代理 token |
| `ciphertalk_poll_interval` | 否 | `3` | MCP 轮询间隔秒数 |
| `astrbot_ob_url` | 是 | `ws://127.0.0.1:11229/ws` | AstrBot aiocqhttp 反向 WebSocket 地址 |
| `bot_nicknames` | 是 | — | 机器人微信昵称列表（群聊 @ 检测用，务必改成真实昵称） |
| `bot_wxid` | 否 | 空 | 机器人自己的 wxid，用于防自回复 |
| `buffer_seconds` | 否 | `5` | 消息缓冲秒数，多条消息合并后推送 |
| `group_reply_mode` | 否 | `"mention"` | 群聊回复模式：`"mention"`（仅 @ 回复）/ `"all"`（全部回复） |
| `web_port` | 否 | `8766` | Web 控制面板端口 |
| `astrbot_attachments` | 否 | 空 | AstrBot 附件目录（图片消息用） |
| `image_caption_provider` | 否 | `"ollama"` | 图片描述服务：`"ollama"` / `"openai"` |
| `image_caption_model` | 否 | `"llava:7b"` | 视觉模型名（如 `llava:7b`、`kimi-k2.6` 等） |
| `image_caption_api_key` | 否 | 空 | openai 兼容视觉服务的 API Key |
| `image_caption_api_base` | 否 | 空 | openai 兼容视觉服务的 API 地址 |
| `image_caption_prompt` | 否 | `请用中文简短描述这张图片的内容` | 图片描述提示词 |
| `ollama_base_url` | 否 | `http://127.0.0.1:61000` | Ollama 地址（provider=ollama 时用） |
| `ollama_timeout` | 否 | `60` | Ollama 请求超时秒数 |

> 说明：发送方式已固定为 UIA，`config.json` 里**不需要**再写 `send_method` / `weflow_send_api`（旧文档里的这两个字段已废弃）。

---

## 消息来源两种模式

### ① `source: "weflow"`（推荐，实时）

走 CipherTalk 补丁的 SSE 实时推送，毫秒级送达。前提是 CipherTalk 已打好 SSE 适配器（第 1 步）。

```jsonc
{
  "source": "weflow",
  "weflow_base_url": "http://127.0.0.1:5031",
  "access_token": "akasha"
}
```

### ② `source: "ciphertalk"`（兜底，非实时）

不想改 / 重建 CipherTalk 时用 MCP 轮询（延迟约 15~60 秒，大群更慢）。前提是 CipherTalk 内部 MCP 代理已开启（默认 `http://127.0.0.1:5032`）。

```jsonc
{
  "source": "ciphertalk",
  "ciphertalk_mcp_url": "http://127.0.0.1:5032",
  "ciphertalk_mcp_token": "",
  "ciphertalk_poll_interval": 3
}
```

---

## 工作原理

1. **接收消息**：桥接器连接 SSE 实时推送（或 MCP 轮询），接收微信消息。
2. **缓冲合并**：多条消息缓冲 N 秒后合并推送，减少 AI 调用次数。
3. **图片处理**：图片消息自动取本地路径 → 视觉模型描述 → 注入文本。
4. **OneBot 推送**：把消息转成 OneBot v11 事件，经反向 WebSocket 推给 AstrBot。
5. **AI 处理**：AstrBot 调用 LLM 生成回复（人格 / 记忆 / 工具调用都在 AstrBot 侧完成）。
6. **回复发送**：AstrBot 回调 `send_msg`，桥接器先做泄漏过滤，再通过 UIA 发回微信。

---

## 常见问题排查

| 现象 | 原因 / 解决 |
|------|-------------|
| 预检提示「无法连接 WeFlow」 | CipherTalk 补丁没启动 / SSE 端口不是 5031；看 CipherTalk 日志有没有 `[WeflowCompat] SSE 服务已启动` |
| 预检提示「Access Token 无效」 | `access_token` 与 CipherTalk 侧 `weflowCompatToken` 不一致 |
| 预检提示「AstrBot 未运行或端口不通」 | AstrBot 没开 OneBot 适配器，或端口不是 11229，或 `astrbot_ob_url` 写错 |
| 群里不回复 | `bot_nicknames` 没填成真实昵称，或 `group_reply_mode` 不是 `all` 时群聊需 @ 机器人 |
| 回复里冒出 `</think>` / `tool_code:` / `<\|begin_of_box\|>` | 桥接器会过滤，但仍建议把 AstrBot 默认模型换成原生支持函数调用的模型（如 DeepSeek 官方直连） |
| 双击 start.bat 报「此时不应有 &&」 | 换用仓库里的 CRLF 版 start.bat，或先 `chcp 65001` |
| 提示「桥接器已在运行（端口 8766 被占用）」 | 已有实例在跑，先关掉旧实例 |

---

## 文件结构

```
Akasha-WeChat/
├── README.md                     # 本文件
├── .gitignore                    # 排除 config.json / bridge.log / __pycache__
└── wechat-weflow-bridge-ob11/
    ├── main.py                   # 入口（启动桥接 + Web 面板 + 单实例保护）
    ├── bridge_core.py            # 桥接核心（SSE 接收 / MCP 轮询 / 缓冲 / 事件构造）
    ├── ciphertalk_source.py      # CipherTalk MCP 轮询源（source=ciphertalk 时用）
    ├── ob_client.py              # OneBot WebSocket 客户端（连 AstrBot）
    ├── ob_protocol.py            # OneBot v11 协议处理 + 泄漏过滤
    ├── uia_sender.py             # UIA 发送器（Win32 hwnd + SendKeys）
    ├── senders.py                # 发送器工厂
    ├── state.py                  # 全局共享状态
    ├── config.py                 # 配置加载
    ├── web_panel.py              # Web 控制面板（http://127.0.0.1:8766）
    ├── preflight.py              # 启动预检
    ├── config.example.json       # 配置示例
    ├── config.json               # 本地配置（已 gitignore，需自行创建）
    ├── requirements.txt          # Python 依赖
    ├── start.bat                 # Windows 快捷启动（CRLF + chcp 65001）
    ├── LICENSE                   # MITNC-1.1 许可证
    └── README.md                 # 快速上手
```

---

## 许可证

[MITNC-1.1](./LICENSE)

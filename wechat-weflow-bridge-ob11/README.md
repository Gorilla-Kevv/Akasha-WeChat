# 微信桥接器（OneBot v11 版）

> 本目录是 Akasha-WeChat 的桥接器核心。完整说明见仓库根目录 [README](../README.md)。

一句话：把 CipherTalk 读到的微信消息，经 SSE 实时推给桥接器，转成 OneBot v11 事件推给 AstrBot；AstrBot 生成的回复再经 UIA 发回微信。

## 架构

```
CipherTalk(补丁版) ──SSE(5031)──▶ bridge ──OneBot v11 WS──▶ AstrBot(aiocqhttp, 11229)
                                        │
                                        └──▶ UIA 发回微信
```

桥接器以 WebSocket **客户端**连接 AstrBot 的 aiocqhttp **服务端**，与 NapCatQQ 连 AstrBot 的方式一致。

## 快速上手

### 1. 装依赖

```bash
pip install -r requirements.txt
```

### 2. 写配置

```bash
copy config.example.json config.json
```

最小配置：

```jsonc
{
    "source": "weflow",
    "weflow_base_url": "http://127.0.0.1:5031",
    "access_token": "akasha",
    "bot_nicknames": ["你的机器人微信昵称"],
    "astrbot_ob_url": "ws://127.0.0.1:11229/ws"
}
```

### 3. 配置 AstrBot

AstrBot WebUI → 创建新机器人 → 平台选 **OneBot v11（aiocqhttp）** → 反向 WebSocket 端口 **11229** → 保存开启。

### 4. 启动

Windows 双击 `start.bat`（含预检）；或 `python main.py`。Web 面板：`http://127.0.0.1:8766`。

## 关键配置项

| 字段 | 说明 |
|------|------|
| `source` | `"weflow"`（SSE 实时，推荐）/ `"ciphertalk"`（MCP 轮询兜底） |
| `weflow_base_url` | SSE 地址，默认 `http://127.0.0.1:5031` |
| `access_token` | 与 CipherTalk 侧 `weflowCompatToken` 一致 |
| `bot_nicknames` | 机器人微信昵称（群聊 @ 检测用） |
| `bot_wxid` | 机器人自己的 wxid（防自回复） |
| `astrbot_ob_url` | AstrBot aiocqhttp 地址，`ws://127.0.0.1:11229/ws` |
| `group_reply_mode` | `"mention"`（仅 @ 回复）/ `"all"`（全部回复） |

其余字段（图片描述、缓冲、轮询等）见根目录 README 的「config.json 字段详解」。

## 工作原理

1. 连接 SSE（或 MCP 轮询）接收微信消息
2. 缓冲合并 → 图片描述注入
3. 转 OneBot v11 事件，经 WebSocket 推给 AstrBot
4. AstrBot 调用 LLM 生成回复，回调 `send_msg`
5. 桥接器做泄漏过滤后，经 UIA 发回微信

## 文件结构

```
wechat-weflow-bridge-ob11/
├── main.py                 # 入口 + Web 面板 + 单实例保护
├── bridge_core.py          # 桥接核心（SSE / 缓冲 / 事件构造）
├── ciphertalk_source.py    # CipherTalk MCP 轮询源
├── ob_client.py            # OneBot WebSocket 客户端
├── ob_protocol.py          # OneBot 协议 + 泄漏过滤
├── uia_sender.py           # UIA 发送器（Win32 hwnd + SendKeys）
├── senders.py              # 发送器工厂
├── state.py                # 全局状态
├── config.py               # 配置加载
├── web_panel.py            # Web 面板（8766）
├── preflight.py            # 启动预检
├── config.example.json     # 配置示例
├── config.json             # 本地配置（已 gitignore）
├── requirements.txt        # 依赖
├── start.bat               # Windows 快捷启动
├── LICENSE                 # MIT
└── README.md               # 本文件
```

## 许可证

MIT

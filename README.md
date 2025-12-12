# AntiEntropyMaid 🧹

> 微信群消息自动总结助手 - 监听消息 → LLM智能总结 → 推送到钉钉

## ✨ 功能

- 📱 **微信监听** - 基于 pywinauto 监听微信 4.x 群消息
- 🧠 **智能总结** - 调用 LLM (OpenAI/DeepSeek等) 提取关键信息
- 🎯 **信息过滤** - 自动忽略闲聊，关注待办、决策、重要通知
- ⏰ **定时推送** - 可配置自动总结间隔
- 🔔 **钉钉通知** - 通过 Webhook 发送 Markdown 格式总结

## 📦 架构

```
微信群消息 ─(pywinauto)─> 消息缓存 ─(定时/手动)─> LLM总结 ─(Webhook)─> 钉钉群
```

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp env.template .env
# 编辑 .env 填入配置
```

### 3. 开启讲述人（首次必做）

微信 4.x 使用自绘 UI，需要先开启 Windows 讲述人才能被 pywinauto 识别：

```
1. 完全退出微信
2. 按 Win + Ctrl + Enter 开启讲述人
3. 等待 5 分钟以上
4. 再按 Win + Ctrl + Enter 关闭
5. 启动微信并登录
```

### 4. 运行

```bash
python main.py
```

## 💻 命令

| 命令 | 说明 |
|------|------|
| `summary` / `s` | 立即执行总结 |
| `status` | 查看状态和缓存 |
| `test [消息]` | 发送测试到钉钉 |
| `help` | 显示帮助 |
| `quit` / `q` | 退出 |

## ⚙️ 配置说明

### 必填配置

| 变量 | 说明 |
|------|------|
| `DINGTALK_WEBHOOK_URL` | 钉钉机器人 Webhook URL |
| `LLM_API_KEY` | LLM API Key |

### 可选配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DINGTALK_WEBHOOK_SECRET` | - | Webhook 签名密钥 |
| `WECHAT_ENABLED` | true | 是否启用微信监听 |
| `WECHAT_WHITELIST_GROUPS` | - | 白名单群名（逗号分隔） |
| `LLM_API_BASE` | OpenAI | API 地址 |
| `LLM_MODEL` | gpt-4o-mini | 模型名称 |
| `APP_SUMMARY_INTERVAL` | 3600 | 自动总结间隔（秒） |

## ⚠️ 已知限制

1. **发送者信息**：微信 4.x 的 UI 不暴露发送者名称给 UI Automation，所有消息显示为"群成员"
2. **窗口聚焦**：需要保持微信窗口打开并显示要监听的群聊
3. **讲述人模式**：首次使用必须按上述步骤开启过讲述人

## 📁 项目结构

```
AntiEntropyMaid/
├── main.py                 # 主程序入口
├── config.py               # 配置管理
├── requirements.txt        # 依赖
├── env.template            # 配置模板
└── services/
    ├── wechat_listener.py  # 微信监听
    ├── dingtalk_sender.py  # 钉钉发送
    └── chat_manager.py     # 消息缓存 + LLM
```

## 📄 License

Apache License 2.0

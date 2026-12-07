# AstrBot 森空岛插件

AstrBot 平台的森空岛（Skland）插件，支持明日方舟和明日方舟：终末地的角色管理、签到、看板查询、角色卡片与公招推荐。

## 功能

- **账号绑定**：扫码登录 / 手动填写 cred 绑定森空岛账号
- **角色同步**：自动同步绑定的游戏角色
- **签到**：
  - `/sk arksign` - 明日方舟每日签到（支持多角色）
  - `/sk efsign` - 终末地每日签到（支持多角色）
  - `/sk sign` - 一键签到全部游戏
- **看板查询**：
  - `/sk arkmr` - 明日方舟纯文本看板
  - `/sk efmr` - 终末地纯文本看板
  - `/sk mr` - 合并看板（同时显示两款游戏）
- **角色卡片**：`/sk arkcard`、`/sk efcard`
- **公招推荐**：`/sk recruit 近卫 输出 群攻`，或直接发送公招截图由 LLM 识别
- **体力预警**：后台每小时检测，理智达到 90% 时主动推送提醒

## 安装

在 AstrBot 的 WebUI 插件市场中搜索 `astrbot_plugin_sklands` 并安装，或手动克隆到插件目录：

```bash
cd AstrBot/data/plugins/
git clone https://github.com/SciNancy/astrbot_plugin_sklands.git
```

重启 AstrBot 即可加载。

## 使用

1. **绑定账号**：发送 `/sk login`，按提示扫码登录
2. **查看看板**：`/sk arkmr` 或 `/sk efmr`
3. **每日签到**：`/sk sign`
4. **角色卡片**：`/sk arkcard` 或 `/sk efcard`

## 指令列表

| 指令 | 说明 |
|------|------|
| `/sk login` | 扫码绑定森空岛账号 |
| `/sk bind <cred> <cred_token>` | 手动绑定 |
| `/sk unbind` | 解绑账号 |
| `/sk sync` | 手动同步角色绑定 |
| `/sk arksign` | 明日方舟签到 |
| `/sk efsign` | 终末地签到 |
| `/sk sign` | 一键签到 |
| `/sk arkmr` | 明日方舟看板 |
| `/sk efmr` | 终末地看板 |
| `/sk mr` | 合并看板 |
| `/sk arkcard` | 明日方舟角色卡片 |
| `/sk efcard` | 终末地角色卡片 |
| `/sk recruit [标签...]` | 公招标签推荐（支持截图） |

## 平台适配

本插件基于 AstrBot 框架开发，支持所有 AstrBot 适配的平台（QQ、WebUI、微信等）。纯文本输出格式在各平台间通用。

## 注意事项

- 首次使用需要先绑定森空岛账号
- Token 会自动刷新，失效时会提示重新登录
- 数据库文件存储在 `data/plugin_data/astrbot-plugin-skland/`，删除后需重新绑定

## 技术说明

- 基于 AstrBot v4.x 插件架构
- 业务逻辑拆分在 `services/` 下，`main.py` 仅负责指令注册
- 使用 SQLAlchemy + aiosqlite 进行数据持久化
- 异步 HTTP 客户端访问森空岛 API

## License

MIT

## 致谢

移植自 [nonebot-plugin-skland](https://github.com/FrostN0v0/nonebot-plugin-skland)，感谢原作者的工作。

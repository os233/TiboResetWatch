# TiboResetWatch

追踪 OpenAI Tibo（[@thsottiaux](https://x.com/thsottiaux)）公开发布的 Codex / ChatGPT Work 重置公告。

- [**最新动态（北京时间）**](data/latest.md) · [监控记录](data/state.json) · [Actions](../../actions) · [公告 Issues](../../issues)
- 识别重置预告、完成公告、重置卡公告及明确的计划变更；过滤普通动态和不明确的暗示。
- 有明确的 PST/PDT/PT 时刻时转换为北京时间；不猜测未公布的时间，也不把公告当作个人额度到账。
- GitHub Actions 每 5 分钟计划检查一次，避开整点，只有识别状态变化才提交。通过 Issues 提醒新公告，帖子 ID 去重；初次运行只同步已知记录，不补发历史提醒。
- 每轮分别检查两个公开来源，按 X 原帖 ID 合并去重；任一来源可用则继续，两个都不可用时保留旧状态并将本次检查标为失败。
- 检查日志分别显示来源数据时间和源内最新公告时间（数据新鲜不代表原帖齐全）；Issues 通过机器人发布的公告标记按原帖 ID 去重，即使标题修改也不会重复提醒；5 分钟是计划间隔，并非送达保证。

**Data: [codex-reset.com](https://codex-reset.com/)** · [数据接口及使用规则](https://codex-reset.com/developers/)；[Reset Beacon](https://resetbeacon.com/) · [公开 API](https://resetbeacon.com/api/docs/)。本项目非 OpenAI 官方服务；两个独立来源均可能漏报或延迟，GitHub 定时运行也可能排队或错过。不是秒级实时服务；公开仓库使用标准 Linux runner 时运行分钟免费。公告分类为本项目规则判断，核实请打开原帖。没有新公告不代表一定没有重置；账户额度需在 [ChatGPT 使用情况](https://chatgpt.com/settings/usage) 自行查看。

## 订阅

在 GitHub 仓库点 Watch → Custom → Issues（或 All Activity），配置 GitHub 手机端通知。是否收到推送取决于 GitHub 的通知设置。若不需要，取消订阅即可。可在 Actions 选择 Tibo Reset Watch → Run workflow 手动刷新；长期不活动时 GitHub 可能暂停计划任务。

## 本地验证

Python 3.10+，只用标准库（Windows 时区转换需要系统时区数据库或 Python tzdata）。不要求 OpenAI/X API Key，不读取私人账户。脚本只从公开 JSON 接口读取数据；本地先运行：

```sh
python -m unittest discover -s tests -v
python watch.py --dry-run
```

运行 `python watch.py` 更新本地快照。Actions 持久化只包含公开贴文信息，不记录个人使用量、密码或令牌。若要停止，禁用 Actions 中的此工作流。

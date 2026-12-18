# 新手 Starter：从第一次核对到让 AI 帮你部署

如果你只想知道「我今天签到了吗」，从桌面工作台开始。它沿用你在官网的登录状态。当日有带签到标签的正积分，才显示「官网已有签到入账」。官网可能要求本人完成验证。

## 第一次用桌面工作台

1. 在[公开发布页](https://github.com/lankerr/2026-glados-checkin/releases/latest)下载 ZIP。Chrome、Edge 选 `chromium`，Firefox 140+ 选 `firefox`。解压到一个准备保留的目录。
2. Chrome 打开 `chrome://extensions`，Edge 打开 `edge://extensions`，开启开发者模式，点「加载已解压的扩展程序」，选择含 `manifest.json` 的目录。Firefox 打开 `about:debugging#/runtime/this-firefox`，临时载入该文件，重启后需重新载入。
3. 从浏览器扩展菜单打开 GLaDOS 工作台，选你平时登录的域名，点「去官网签到」。在打开的官网标签页确认账号。今天尚未签到就先在官网完成签到，已经签过则保留这个标签页。
4. 回工作台点「核对官网流水」。余额增加也可能来自补偿。例如，同样是今天 +4，标为补偿时仍待确认，标为签到时才算入账。[界面对照图](desk-walkthrough.md)

### 想等 Current Index 降到某个值再去官网

在工作台勾选「启用指数提醒」，填入阈值，点「保存并核对」。保留普通窗口中所选域名的**一个**官网签到页或网络页。以阈值 80 为例，读到 79 会提醒，80 和 89 会继续等。指数卡显示官网分数和数据时间；官网要求登录或数据超过 24 小时时会显示原因。

浏览器运行期间每 15 分钟检查一次。比如北京时间 20:54 读到 80 会继续等；到了 21:00 或之后首次检查，即使指数仍为 80，也会补提醒。休眠或关机可能延后。每个浏览器配置每天最多发一次指数提醒，工作台读到当天签到入账或扣分后就停止当天的指数提醒。切换站点后需重新启用。提醒后由你决定是否前往官网，奖励以账号流水为准。取消勾选并保存即可停用。[官网指数页](https://glados.network/console/network) · [社区提案 #45](https://github.com/lankerr/2026-glados-checkin/issues/45)

## 按设备和目的选入口

| 目的 | 从哪里开始 | 第一次怎样验收 |
| --- | --- | --- |
| 手机查账、看本地通知 | [安卓 Termux](android-ledger.md)，在仓库目录执行 `bash termux/bootstrap.sh` | 先用 `python update_streak.py --test-notification` 看通知栏，再填私有配置并运行 `bash termux/run-ledger.sh`。锁屏调度单独启用。 |
| 每天在 GitHub 看多账号汇总 | Fork 仓库，在自己仓库的 Settings → Secrets and variables → Actions 添加 Secret `GLADOS_COOKIE`，有需要再配置 `GLADOS_USER_AGENT`。启用 Actions，选 **Daily Streak Report → Run workflow** | 看 Summary 的北京时间、已入账、签到扣分、待确认和读取失败账号数。日报只读最近可见的 10 条流水。 |
| NAS / Docker | [先运行断网样例](desk-walkthrough.md#container)，再跟随[本人账号部署](desk-walkthrough.md#nas-account) | 样例返回一次本地 GET。个人配置应显示本人流水的日期和结果。 |
| NixOS 定时只读 | 在[模块配置](usage.md#nixos)选择 `mode = "ledger"` 并提供私有运行时凭据文件 | 用 `systemctl start glados-checkin.service` 手动运行，用 `journalctl -u glados-checkin.service -n 20` 查看结果，再检查 timer。 |
| Windows / Linux 的签到与消息推送 | [本地配置](../README.md#local)及[推送设置](usage.md)。支持微信、Telegram，完整模式另有可选的积分兑换 | 初次核对用上面的只读入口。需要完整模式时先检查 `EXCHANGE_PLAN`，希望保留积分就设为 `off`。官网出现验证时由本人操作。 |

## 直接复制给部署 AI

用 NAS 做第一次实验时，先在 NAS 终端取得**项目源码**，并进入包含 Dockerfile 的目录树。首次构建需要联网。下面的样例在运行时断网，预期输出是连续 1 天和 `GET /api/user/points (loopback), 1 request`。

```sh
git clone https://github.com/lankerr/2026-glados-checkin.git
cd 2026-glados-checkin
docker build -f docs/examples/ledger/Dockerfile -t glados-ledger-guide:0.2.1 .
docker run --rm --network none --read-only glados-ledger-guide:0.2.1
```

把方括号换成你的设备和目的。AI 需要能够操作相应设备或仓库。

> 我的设备是 [Windows + Edge / Android + Termux / 群晖 Docker / NixOS / GitHub Fork]。目标是 [手动签到后核对 / 每天只读日报 / 指数低于 80 时提醒]。项目是 https://github.com/lankerr/2026-glados-checkin 。请先读主线 README 和 docs/starter.md，确认适合我的入口和现有配置。先用样例或本地测试验证安装，再带我填写本人账号。Cookie、验证码、推送密钥由我在官网、私有配置或 GitHub Secrets 中填写，聊天和日志只显示是否配置。第一轮先做只读核对，把实际日期、运行模式和输出结果告诉我。需要定时任务时列出任务名称、启用与取消方式，等我选定时间再注册。请说明如何更新和卸载。

**如何判断 AI 部署成功？** 如果只看到「测试通知已发送」，去通知栏找它；如果只看到 Actions 绿灯，打开运行摘要找当日入账数；如果显示「待确认」，打开官网检查当天流水。重新部署时重用原配置，关闭提醒就取消勾选并保存，移除桌面工作台用浏览器扩展管理页。安卓定时任务按注册编号取消，步骤见[手机教程](android-ledger.md)。

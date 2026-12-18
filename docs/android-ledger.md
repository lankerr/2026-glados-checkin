# 在安卓手机核对今天有没有签到入账

这个入口适合已经从电脑或官网签过到、想在手机上核对结果的人。它逐个账号读取最近 10 条积分流水，按北京时间找当天带签到标签的正数入账。终端显示各账号的最近可见签到日期和连续天数，安卓通知只显示已确认入账的账号数。

## 第一次使用

1. 安装 Termux。想收本地通知的，请从与 Termux 相同的发行渠道安装 Termux:API 安卓应用，并允许系统通知。仅看终端结果也可以使用此脚本。[Termux:API 安装说明](https://github.com/termux/termux-api#installation)
2. 在 Termux 中下载项目，运行安装脚本。它安装 Python、pip、requests 和 Termux:API 命令，并打印私有配置文件的位置。重复运行会保留已有配置。每日任务由下方的可选步骤注册。

   ```sh
   pkg install git nano
   git clone https://github.com/lankerr/2026-glados-checkin.git
   cd 2026-glados-checkin
   bash termux/bootstrap.sh
   ```

   可先运行 `python update_streak.py --test-notification`。它不需要 Cookie，也不访问官网。若提示命令已接受，请查看通知栏能否看到“GLaDOS 通知测试”；若命令失败，检查 Termux:API、权限和命令来源。命令返回 0 不能证明手机已经显示通知。

3. 用编辑器打开安装脚本显示的配置文件。下面是默认路径。如果已经手动装好依赖，单独运行 `python termux/init-config.py` 也可以创建模板。

   ```sh
   nano ~/.config/glados-termux/env
   ```

   新文件权限为 `600`，模板中的 `GLADOS_COOKIE` 为空。在编辑器中填入自己的值。请使用 Termux 私有目录；不要保存到手机的共享下载目录。重复运行会保留现有配置；如果命令提示权限过宽，先确认文件是自己的，再运行 `chmod 600 ~/.config/glados-termux/env`（自定义配置请用实际路径）。符号链接或非普通文件不会被覆盖。运行日报时会按 shell 语法读取配置，仅使用自己创建的文件。

   ```sh
   GLADOS_COOKIE='gld:sess=替换为自己的值; gld:sess.sig=替换为自己的值'
   ```

4. 在仓库目录运行。下次核对只需重复这条命令。

   ```sh
   bash termux/run-ledger.sh
   ```

初始化和手动运行共用配置路径：优先 `GLADOS_TERMUX_ENV` 指定的文件，其次是 `GLADOS_TERMUX_CONFIG` 目录下的 `env`。建议使用绝对路径，并在同一终端导出变量。运行日报时，显式指定的文件不可读会报错并停止；未指定且默认文件不存在时，可以使用终端已导出的 `GLADOS_COOKIE`。下方安卓定时任务不会继承当前终端的自定义路径。

## 怎样看结果

| 看到什么 | 含义和下一步 |
| --- | --- |
| 已确认签到入账 1/2；待确认 1 | 两个账号中有一个今天收到了签到积分；另一个读到了流水，暂未看到当天签到入账。如果显示「读取失败 1」，应先检查读取错误。 |
| ⚠️ 签到扣分 1；已确认签到入账 0/1 | 今天看到了带签到标签的负积分。请先暂停重复提交，到官网核对完整流水。只读任务不会提交签到或兑换。 |
| 最近可见签到为昨天 | 最近 10 条里没看到今日签到，活动积分和补偿积分不计入。可打开官网签到页核对当天记录。 |
| HTTP 401 或 403 | 官网拒绝了本次读取。请本人打开官网检查登录状态，按页面提示完成验证。 |
| 本地通知命令未成功 | 每个账号的结果仍在终端。检查 Termux:API 应用、命令和安卓通知权限。 |

## 可选：让安卓每天核对一次

先手动运行成功，再用 `termux-job-scheduler --pending` 查看手机已有的任务。以下示例选用编号 `5402`，请确认该编号空闲；已占用就另选一个。注册命令在仓库目录运行，任务读取上面的默认私有配置文件。

```sh
termux-job-scheduler --job-id 5402 --script "$PWD/termux/run-ledger.sh" --period-ms 86400000 --persisted true --network any
termux-job-scheduler --pending
```

安卓决定实际唤醒时间，约每 24 小时读取一次。需要停用时，按实际编号执行 `termux-job-scheduler --cancel --job-id 5402`，再用 `--pending` 核对。两个管理命令的参数已按 [Termux:API 命令源码](https://github.com/termux/termux-api-package/blob/master/scripts/termux-job-scheduler.in)核对。手机定时唤醒和通知送达仍待真机验证。

感谢 @chengchang1987-cloud 提出手机端需求，感谢 @lankerr 将 Termux 配置和本地通知整理成提案。[Issue #40](https://github.com/lankerr/2026-glados-checkin/issues/40) · [PR #54](https://github.com/lankerr/2026-glados-checkin/pull/54)

### 不用账号测试锁屏调度

从 Termux 私有目录中的仓库运行。先用 `termux-job-scheduler --pending` 确认示例编号 **5403** 空闲；重用编号会替换原任务。用单独的编号注册以下测试，不会读取 Cookie、访问官网或更改编号 5402 的日报。

```sh
termux-job-scheduler --job-id 5403 --script "$PWD/termux/probe-job.sh" --period-ms 900000 --network none
termux-job-scheduler --pending
```

测试使用 `--network none`，让安卓在离线时也能派发本地通知。上面的流水日报需要访问官网，因此使用 `--network any`，没有可用网络时会等待。

记下锁屏时间，让手机自然调度。15 分钟是请求的间隔，实际执行可能更晚。再记下亮屏时间，解锁后查看：

```sh
cat ~/.local/state/glados-termux-probe/last-run
termux-job-scheduler --cancel --job-id 5403
termux-job-scheduler --pending
```

把 `started_utc` 换算成手机当地时间，与锁屏、亮屏时间比较。只有落在两者之间的本次回执，才能确认脚本在熄屏时启动。如果时间相同、早于锁屏或晚于亮屏，请写「熄屏执行待确认」。

`notification=accepted` 表示通知命令成功返回，请另行确认通知栏是否出现「GLaDOS 调度测试」。`failed` 表示脚本已启动但通知命令失败，`pending` 表示脚本写下启动回执后还在等待通知结果。没有新回执时记录观察时长即可。

**取消后也要看命令输出。** Android 11、Termux:API 应用 0.53.0 与命令包 0.60.1 的组合曾在取消时提示 `Unsupported argument type: --el api_server_starttime`，返回 0 且待执行列表为空，系统仍保留该任务。遇到同一提示，请记录「取消待确认」。若手机已经启用 ADB，可以从电脑执行 `adb shell cmd jobscheduler get-job-state com.termux.api 5403`（换成实际编号）。`waiting` 表示仍在队列，`Could not find job` 表示系统已找不到该编号。[模拟器验收记录](https://github.com/lankerr/2026-glados-checkin/issues/40#issuecomment-7353399784)

Android 14 配合同一组 Termux 版本时，取消和查询也曾返回 0、输出为空，系统仍显示 `waiting`。若确认测试任务仍在，并希望取消，可在已获授权的 ADB 连接中按编号处理。下例适用于 Termux 装在主用户 0 的手机；其他用户或工作资料须换成实际用户 ID。把两条命令里的 `5403` 都换成你注册的测试编号。

```sh
adb shell cmd jobscheduler cancel -u 0 com.termux.api 5403
adb shell cmd jobscheduler get-job-state -u 0 com.termux.api 5403
```

[查看 Android 11 模拟器通知栏截图](../images/android-scheduler-notification-api30.png)。图中「GLaDOS 调度测试」由熄屏期间自然启动的脚本发送；上方还保留了同次测试中的两条 Termux:API 错误通知。

真机反馈请集中到 [Issue #40](https://github.com/lankerr/2026-glados-checkin/issues/40)：安卓与 Termux 版本、测试通知是否可见、锁屏后是否按计划运行、取消后编号是否消失。无需提供账号或完整日志。

# GLaDOS 签到工作台

[签到方案与逐项致谢](../docs/checkin-options.md)

[跟着截图安装、核对流水与排障](../docs/desk-walkthrough.md)

在官网标签页完成签到和验证，回到工作台点 **核对官网流水**。首页显示所选站点返回的脱敏账号、读取时间、余额和最近 10 条有效流水。官网将一条正变动明确标为签到，并且入账日期属于北京时间今天时，工作台才显示 **官网已有签到入账**。其他来源的积分、缺失的流水和未知类型都会保留各自的状态。

如果当天有带签到标签的负积分，工作台会优先显示 **今日签到流水有扣分**，并停止当天的指数提醒。请先在官网核对完整流水。[扣分示例](../docs/desk-walkthrough.md#debit)

## 安装

可从 **[Releases v0.3.1](https://github.com/lankerr/2026-glados-checkin/releases/tag/v0.3.1)** 直接下载打包好的浏览器压缩包，或按文末命令从源码构建：

| 浏览器 | 安装包 | 安装入口 |
| --- | --- | --- |
| Chrome / Edge | `glados-desk-chromium-0.3.1.zip` | 解压，在 `chrome://extensions` 或 `edge://extensions` 开启开发者模式，选择「加载已解压的扩展程序」，选含 `manifest.json` 的文件夹 |
| Firefox 140 及以上 | `glados-desk-firefox-0.3.1.zip` | 解压，打开 `about:debugging#/runtime/this-firefox`，点「临时载入附加组件」，选择 `manifest.json`。此包未签名，重启后需再次载入 |

安装后点击工具栏里的扩展图标，可打开完整工作台。源代码使用项目现有图标，两个浏览器包共用页面和读取逻辑。

**从旧版升级。** 0.2.2 修复了官网返回字符串 `"0"` 时有效流水被判为读取失败的问题。Chrome / Edge 可将新版解压覆盖到原来加载扩展的文件夹，再到扩展管理页点「重新加载」，确认版本为 0.3.1。Firefox 重新临时载入新版的 `manifest.json`。[问题反馈 #58](https://github.com/lankerr/2026-glados-checkin/issues/58) · [修复 #60](https://github.com/lankerr/2026-glados-checkin/pull/60)

## 第一次使用

1. 选择你已登录的 GLaDOS 域名，点 **去官网签到**。工作台会打开或切换到当前窗口中的官网签到页。
2. 在官网确认账号，完成签到及官网要求的验证。回到工作台，点 **核对官网流水**。如果你已通过现有本地任务签到，直接核对即可。
3. 查看 **官网积分流水** 与 **本机操作记录**。后者只记录打开页面和读取流水等动作。官网可能只给余额、缺少业务标签或只返回最近的一部分流水，此时当天签到状态可能仍待确认。
4. 需要通知时勾选 **北京时间 09:30**。首次安装默认关闭提醒。浏览器关闭或设备休眠会影响送达时间。
5. 想按官网网络指数选择时间，可启用 **Current Index**，填阈值并点「保存并核对」。每 15 分钟在所选域名的一个普通签到页或网络页读取同源 `/api/user/network-insight`，取最近 24 小时内的 `data.current.score`，低于阈值时提醒。截止时间为北京时间 21:00。当天提醒过或工作台已核对到签到入账，就会停止当天的定时读取。[操作示例](../docs/starter.md)

同一窗口存在多个匹配的签到标签页时，请保留要核对的一个。读取前后会核对官网账号，账号切换、失效或网络错误会清空本次展示。对于已迁移到 Railgun 的账号，这版没有对应站点适配。

## 数据与权限

点「核对官网流水」时，扩展在选定的官网标签页读取 `/api/user/status` 和 `/api/user/points`，复用该页的登录会话。扩展只在读数时运行站点脚本。余额、流水和脱敏账号随工作台页面关闭而释放。本机存储保存域名偏好、提醒设置和最近 30 次操作的时间、域名及类别。「清空记录」能清除操作历史。

旧版 `v0.1.x` 自动点击插件因 MV3 隔离世界响应捕获失效、单域名硬编码及后台隐藏页无法完成人机验证已停用，详见[旧版停用与迁移说明](../extension/README.md)。

## 从源码构建

在仓库根目录执行以下命令。打包只依赖 Python 标准库。

```sh
python webextension/build.py --out dist
node --test webextension/tests/core.test.cjs
```

输出目录同时包含两个可加载的文件夹及对应 ZIP。浏览器验收脚本可用独立配置和本地模拟数据复跑。Chromium 测试使用 Playwright，Firefox 测试使用 Selenium、geckodriver 和 cryptography；参数见 `webextension/tests/browser_smoke.py --help` 和 `webextension/tests/firefox_smoke.py --help`。

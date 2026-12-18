# Surge 和 Quantumult X 的本地提醒与只读流水

感谢 @Takdrift 提出 [#76](https://github.com/lankerr/2026-glados-checkin/issues/76)。本方案是独立试用脚本。已在 Node 中模拟两套客户端接口，仍待真机定时与通知回执。其他客户端的兼容性尚未验证。

## 先试本机提醒

将 [glados-ledger.js](../mobile/glados-ledger.js) 保存到客户端的本机脚本目录，保留文件名。选择下面一条规则加入现有配置的对应区段。示例按设备时间每天 09:30 运行，已有同名区段时只加任务行。

**Surge**

```ini
[Script]
GLaDOS = type=cron,cronexp="30 9 * * *",script-path=glados-ledger.js,timeout=12
```

**Quantumult X**

```ini
[task_local]
30 9 * * * glados-ledger.js, tag=GLaDOS, enabled=true
```

先在客户端手动运行一次。看到「仅本机提醒，未查询账号」就说明通知通道可用。默认无需 Cookie，不发送网络请求。若只想提醒自己去官网，这一步就完成了。要停用时删除任务行。

## 可选的单账号只读核对

查账只面向 **glados.cloud** 的本人会话。需要 Surge iOS 5.9.0 / Mac 5.5.0 或更新版，或 Quantumult X build 934 或更新版，确保客户端支持关闭重定向和自动 Cookie 管理。版本不明确时请保留默认提醒。

客户端的脚本存储可能被其他脚本访问，请求头也可能出现在客户端流量记录里。仅在可信、私有的环境使用。不要把凭据写进脚本、配置、订阅、同步目录或 Issue，也不需要开启 HTTPS 解密。

如果已在使用本机键值管理工具，在 Surge 的 `$persistentStore` 或 Quantumult X 的 `$prefs` 里按顺序设置下列字符串。找不到私有存储入口时可以继续使用提醒，或改用[浏览器工作台](../webextension/README.md)。

| 键名 | 值 |
| --- | --- |
| `glados.ledger.cookie` | 当前账号的一行 Cookie 值，省略请求头名称 |
| `glados.ledger.ua` | 同一会话的 User-Agent 值 |
| `glados.ledger.enabled` | 最后设为 `1` 开启查账 |

手动运行，检查只向官网发起一次 `GET /api/user/points`。按北京时间核对前 10 条流水。有签到负积分时优先提醒扣分，只有签到正积分时提示入账，没看到明确证据时显示待确认。读取失败或遇到验证就停止，回官网核对。脚本不会提交签到、兑换、重试或处理人机验证。

要恢复本机提醒，先删除 `glados.ledger.enabled`，再清除另外两项。反馈只需客户端版本、手动和定时通知是否出现，切勿提供流量记录。

配置依据见 [Surge 定时脚本](https://manual.nssurge.com/scripting/cron.html)、[Surge JavaScript API](https://manual.nssurge.com/scripting/api.html)、[Quantumult X 配置示例](https://github.com/crossutility/Quantumult-X/blob/master/sample.conf)和[定时任务示例](https://github.com/crossutility/Quantumult-X/blob/master/sample-task.js)。

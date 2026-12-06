# Star 与 Fork 曲线数据说明

首页列出查询当天的 GitHub 官方 Star、Fork 和 Watcher（订阅者）总数。[每日 CSV](star-fork-history.csv) 的两条曲线从建仓日起，按 UTC 日期累计目前仍可枚举的星标时间和 Fork 创建时间。取消的星标和已删除的 Fork 没有可供还原的完整日期。递归网络包含间接 Fork，以仓库 ID 去重，终点可能与 GitHub 给根仓库的计数不同。

2026-12-06 刷新时，官方为 116 Stars、360 Forks、0 Watchers。两条曲线的终点分别是 116 和 363。[官方计数快照](repo-count-snapshots.csv)保留了 11 月 16 日和本次的实际读数。上次未记录 Watcher，表中留空。GitHub 不提供逐日订阅人数历史。

在仓库根目录用已登录的 GitHub CLI 和 Python 刷新：

```sh
python -m pip install matplotlib
python scripts/update_repo_history.py
```

脚本通过 GitHub REST API 分页读取数据，更新 README、SVG、每日 CSV、官方快照和 `star_history.json`。同一天重跑只更新当天的快照。[Star 列表](https://docs.github.com/en/rest/activity/starring#list-stargazers) · [Fork 列表](https://docs.github.com/en/rest/repos/forks#list-forks)

## 11 月 16 日的历史版本

该次使用 [star-history/star-history](https://github.com/star-history/star-history) 的 `XYChart` 在本地绘制，组件版本为 `8f5608175d95aa224c656e8b4efa55ed094b889f`。[原版说明与图表](https://github.com/lankerr/2026-glados-checkin/blob/v2026.11.26/docs/star-fork-data.md) · [组件许可证](star-history-LICENSE.txt)

### 当时的数据口径

- 仓库：[lankerr/2026-glados-checkin](https://github.com/lankerr/2026-glados-checkin)。查询时仓库接口返回 **108 Stars / 347 Forks**。
- Star 曲线：GitHub [`stargazers/history`](https://api.github.com/repos/lankerr/2026-glados-checkin/stargazers/history) 两页，共 44 个周记录，将返回的每日创建数量累计，终点 **108**。这不是每天实时记录的净 Star 余额；无法由此恢复已取消的星标。GitHub 文档说明日/周边界不保证与 UTC 对齐，图仅将 API 日期标签映射到横轴，不声称北京时间日统计。
- Fork 曲线：先取根仓库 `forks` 四页共 303 条，再递归取其中有下级 Fork 的 6 个仓库，得到 47 条额外记录；按仓库 ID 去重后，共 **350 个可见 Fork 网络仓库**。47 个额外仓库逐个 GET 核验 `fork=true` 且 `source.id=1140052622`，属于本项目网络，包含间接 Fork。曲线按创建时间 `created_at` 的 UTC 日期累计。
- **图上大字 347 为根仓库官方 `forks_count` 快照，曲线终点 350 为递归枚举结果**。两者差 3，原因本次未确定，不能视为同一口径或将曲线缩放、补点强行对齐。曲线不能还原已删除、不可见或断开关联的历史 Fork，也不是逐日官方净总数。
- 此次找到的间接 Fork 说明早先“缺少 44 个是隐藏/风控账户”的解释没有证据；不能根据总数差额判断原因。
- 不根据曲线断言公告、推广或修复带来的因果效果。未添加未经证实的“修复成功”事件标记。

当时使用的 Star 周数据来自 [GitHub 星历史 API](https://docs.github.com/en/rest/activity/starring?apiVersion=2026-03-10#get-repository-star-history)。

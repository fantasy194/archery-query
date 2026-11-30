---
name: archery-query
description: 使用 Archery 和当前 Chrome 登录态查看用户可查询的数据库，在 Online Query 中执行只读 SQL 并核对结果。适用于查询权限验证、小样本读取和指定库的只读查询。
---

# 使用 Archery 查询数据库

## 浏览器登录态是前提

先加载「使用浏览器登录态」插件（browser-login-status-local）的 browser-login-status 技能，按其说明对用户指定的 HTTPS origin 调用 plan_site_research。若插件不可用，说明缺少的前提。插件提供的存储概况只能描述浏览器存储情况；确认身份要看 Archery 对当前会话的实际响应。

优先使用插件明确支持的 Archery 操作。如果其当前版本没有 Archery 业务查询，使用浏览器控制工具，在用户已登录的同一 Chrome 配置中新开标签页。凭据始终留在浏览器内。遇到登录页时请用户在目标站点完成登录。同一用户在不同环境的权限应分别验证。

## 选择目标并执行

- 在提供查询范围 API 的部署上，用浏览器访问同源的 `/api/v1/query/scope/`。业务码 `OK` 表示可以读取查询范围。`unrestricted_instances` 列出的实例即使没有单独的 `privileges` 记录，也可能可查。接口不存在时，以 Online Query 页的实例、数据库选择器和实际执行结果为准。
- 打开同源的 `/sqlquery/`，选实例，等待数据库列表加载，再选库。根据目标引擎编写只读语句，确认编辑器中将执行的语句和选区，点击 **SQL Query**。区分本次 **Execute Result** 和页面原有的 **Query History**。
- 用户只想演示读取效果时，可以在其授权范围内自选库。下面的 MySQL 查询从当前库读取最多三条表目录记录。用户指定业务数据时，选择所需列并限制样本行数。

```sql
SELECT TABLE_NAME AS table_name, TABLE_TYPE AS table_type
FROM information_schema.tables
WHERE table_schema = DATABASE()
ORDER BY TABLE_NAME
LIMIT 3;
```

报告实际环境、库名、返回的列和样本；耗时采用结果页显示的值。遇到拒绝、错误或空结果时分别说明。直接验证 `POST /api/v1/query/` 的任务需要看到该 POST 的实际响应；权限范围 GET 和 Online Query 页执行成功只证明各自的路径。采用 Django 会话的 POST 还需满足站点的 CSRF 校验。

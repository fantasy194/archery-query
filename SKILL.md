---
name: archery-query
description: 按 PROD 或 UAT 定位 Archery，使用「使用浏览器身份」后台提交只读查询，区分 HTTP 回执与实际数据结果。
---

# 使用 Archery 查询数据库

## 环境和会话

用户说“生产”时取 `prod`，说“UAT”时取 `uat`。两个环境的实际 HTTPS 地址存放在本机独立技能目录的 `references/environments.json`。独立技能和插件入口均从 `$CODEX_HOME/skills/archery-query/references/environments.json` 读取（未设置 CODEX_HOME 时使用 `~/.codex`）。若没有本机映射，使用用户明确提供的来源。环境不明确且上下文无法确定时，询问用户。整个查询固定到选定来源。

后台提交直接使用下文的 browser_request，无需预查存储。用户另行要求诊断存储时，「使用浏览器登录态」0.5.0 支持站点存储检查。需要检查 Chrome 是否能定位目标页时，调用 `request_storage_overview({host: origin})`，其中 origin 为选定环境的完整 HTTPS 来源。用返回的 requestId 调用 `get_request_result({requestId, waitMs: 30000})`。若当前工具描述仅接受 origin，使用兼容参数 `{origin}`。

- complete：核对实际来源；tabId 标识采集页。Cookie 开关与存储条目数只表明浏览器存储状态。即使计数为零，仍以 Archery 的认证响应判断登录状态。
- ambiguous：依据用户指定的环境选择返回的准确来源；无法唯一确定时询问。no_match：说明目标页尚不可访问，可由用户在该站点启用扩展的“自动响应此网站”。
- pending：在有效期内等待；持续无响应时用 get_receiver_status 检查接收端。过期后按需重新发起。

## Mongo 有哪些表、集合或数据库

这是元数据请求。无需用户预先知道库名，也无需读取文档。列出名称需要能返回 JSON 正文的已授权客户端。只有 status/count 的浏览器工具无法列出名称。可直接运行本技能随附的元数据客户端：

`python <本技能目录>/scripts/mongo_collections.py --env prod`（测试环境使用 uat，指定库时追加 --database 库名）。客户端使用本机映射和调用方配置的短期用户 Bearer，变量名分别是 ARCHERY_PROD_ACCESS_TOKEN 和 ARCHERY_UAT_ACCESS_TOKEN。令牌由用户通过受信任的本机渠道提供，勿在聊天中索取或输出。浏览器扩展的存储概况不提供该令牌。

无论哪种客户端，先 GET /api/v1/query/scope/ 筛选 db_type 为 mongo 的可见实例。逐实例 POST /api/v1/query/schema/，传 instance_name、resource_type=database，再对返回的每个目标库传 resource_type=table 和 db_name。按实例、库列出 result 中的集合名。标注 filtered_by_privilege；失败和部分结果要与确认的空集合区分。若客户端返回 401，应说明需为当前环境提供有效用户身份，不重复匿名请求。

## 后台 SQL 查询

使用「使用浏览器身份」的 browser_request，继承 Chrome 中目标环境的会话。host 取上面解析出的完整 HTTPS 来源。实例与数据库已知时直接提交一次，不打开或激活页面，不导出 Cookie。调用示例（替换三个占位符）：

```json
{"host":"<环境来源>","path":"/api/v1/query/","method":"POST","body":{"instance_name":"<实例>","db_name":"<数据库>","sql_content":"SELECT 1 AS ok","limit_num":1},"result":"status"}
```

扩展负责会话与 CSRF。若 state 为 claimed，用同一 id 调 browser_action_result 等待；outcome_unknown 时先核对原请求。401 表示认证失败；403 可能来自 CSRF 或权限检查。仅在需要诊断时对照同源 GET /api/v1/query/scope/。

completed 且 HTTP 200 表示已取得 HTTP 回执。Archery 也用 HTTP 200 表示部分业务错误。当前 status 仅返回状态码，count 仅适用于顶层数组或 items 数组。用户要看数据时，需要工具能够返回业务 JSON，核对 status=0、code=OK 后再展示实际查询结果；只有 HTTP 回执时明确报告未取得行数据。

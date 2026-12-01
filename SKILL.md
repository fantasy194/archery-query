---
name: archery-query
description: 在 Archery PROD 或 UAT 查询当前用户可见的实例、数据库、表、Mongo 集合或少量业务数据，支持使用 Chrome 身份在后台提交只读请求。
---

# 使用 Archery 查询数据库

先确定环境、业务范围和用户要的结果。生产使用 prod，测试环境 UAT 使用 uat。从 `$CODEX_HOME/skills/archery-query/references/environments.json` 读取对应 HTTPS 来源；CODEX_HOME 未设置时使用 `~/.codex`。也可使用用户明确指定的来源。每次请求固定到所选环境。

## 先选择能回答问题的请求

| 用户想知道 | 请求及返回字段 |
| --- | --- |
| 能看到哪些实例 | GET `/api/v1/query/scope/`，读 `instances` 中的 `instance_name`、`db_type` |
| 某项目有哪些数据库 | 从可见实例按项目名称、已知别名和用户指定范围筛选，逐个 POST `/api/v1/query/schema/`，正文为 `{"instance_name":"<实例>","resource_type":"database"}`，读 `result` |
| 某库有哪些表或 Mongo 集合 | 同一 schema 接口，传 `instance_name`、`db_name`、`resource_type: "table"`；只有用户明确限定 Mongo 时才筛选 mongo 引擎 |
| 读业务数据或测试查询 | 实例和库已知时直接 POST `/api/v1/query/`，正文包含 `instance_name`、`db_name`、`sql_content`、`limit_num`；读 `column_list` 和 `rows` |

例如“RPT prod 有哪些库”：在 Rate Parity 项目语境下，将 RPT、rate-parity、rate_parity 作为实例名称的匹配线索（忽略大小写和分隔符）。检查所有匹配的引擎，只列当前可见数据库，按实例分组。不同实例上的同名库分别保留。已有明确实例名时可以直接查 schema。只有存在歧义且会影响答案时才追问。库名须来自本次授权范围内的 schema 结果；仓库配置、历史示例和实例名只用于定位。若 filtered_by_privilege 为 true，说明范围受当前用户权限限制。

## 用浏览器身份在后台提交

发现「使用浏览器身份」插件的 `browser_request`，按其本次实际工具描述传参。使用所选环境的完整来源作为 host、上表的站内路径作为 path，POST 的 body 传 JSON 对象。无需先检查 Cookie、打开查询页面或使用 browser-use。探测查询可用：

```json
{"host":"<环境来源>","method":"POST","path":"/api/v1/query/","body":{"instance_name":"<实例>","db_name":"<库>","sql_content":"SELECT 1 AS ok","limit_num":1},"result":"status"}
```

**按需要的结果选择回执。** 工具支持业务 JSON 时，列名、列库和读数据都使用该能力。已核对的 0.4.2 只提供 status 和 count。status 可以验证后台提交并报告 HTTP 状态；count 只统计顶层数组或 items 数组，无法读取 Archery 的 instances、result 或 rows。只获得状态码时，明确告诉用户能验证到哪一步；HTTP 200 也可能包含业务错误。展示名称或行数据前应核对业务 status=0 和 code=OK。新版本以实际暴露的工具参数为准。

若工具未加载，说明缺少浏览器身份工具；若缺的是返回正文的能力，说明这一具体限制。不要改用匿名 HTTP 来判断 Chrome 是否登录。有现成、获授权且能读取正文的用户 API 客户端时可继续查询；下文脚本只适用于其指定用途。

## 可选的 Bearer 元数据客户端

仅在对应环境已配置短期用户 Bearer 且允许使用时，使用随技能提供的 Python 客户端。检查环境变量是否已设置即可，不输出其值。变量名为 ARCHERY_PROD_ACCESS_TOKEN 或 ARCHERY_UAT_ACCESS_TOKEN。

- 列项目数据库：`python <技能目录>/scripts/mongo_collections.py --env prod --list-databases --project rate-parity`。此模式匹配所有引擎，仅访问匹配实例的库目录。
- 明确要列 Mongo 集合：`python <技能目录>/scripts/mongo_collections.py --env prod`，可用 `--database <库>` 限定范围。

浏览器请求若为 claimed，用同一 id 等待；outcome_unknown 时先核对原请求。401、403 和业务错误要标明来自哪个客户端、哪个环境和哪一步。部分失败时保留已确认结果，不能把未查询或无权限报告为空。

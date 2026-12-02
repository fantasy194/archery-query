---
name: archery-query
description: 通过 Archery MCP 查询 UAT 或 PROD 的可见实例、数据库、表、Mongo 集合、列和只读 SQL 结果。
---

# 使用 Archery 查询数据库

所有工具都传 `environment`（`uat` 或 `prod`）。使用用户指定的环境和业务范围。

- **找实例或问“RPT 有哪些库”**：调用 `archery_instances`，可传 `project: "rpt"`。对各匹配实例调用 `archery_schema`，传 `instance_name` 和 `resource_type: "database"`，按实例展示返回的库名。保留所有匹配引擎。
- **列表或集合**：调用 `archery_schema`，传 `resource_type: "table"`、`instance_name` 和 `db_name`。列字段时改为 `"column"` 并传 `tb_name`。需要时传 `schema_name`。报告 `result`；`filtered_by_privilege` 为 true 时注明范围受权限限制。
- **查数据**：使用 `archery_query`，传 `instance_name`、`db_name`、`sql_content` 和所需的 `limit_num`。目标明确时直接提交。连通测试可用 `SELECT 1 AS ok`。按 `column_list` 解读 `rows`，可引用 `meta.query_log_id` 供核对；错误、零行和部分结果分别说明。

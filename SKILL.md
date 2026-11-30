---
name: archery-query
description: 通过使用浏览器登录态插件的后台 Archery 适配器提交只读 SQL，读取 POST /api/v1/query/ 的结果。适用于指定库查询和少量数据采样。
---

# 使用 Archery 查询数据库

从用户指定的 Archery HTTPS 来源、实例和数据库开始。使用「使用浏览器登录态」插件，先检查当前提供的工具是否包含专用的 Archery 后台查询操作。若没有，告知用户缺少后台适配器并停止；不调用 browser-use、CDP 或其他浏览器控制工具，不打开标签页或 Online Query。

通过专用适配器在浏览器内复用当前站点会话，向同源固定路径 `POST /api/v1/query/` 发送 JSON。会话和 CSRF 处理留在适配器内，不向聊天、命令行或日志导出 Cookie。目标实例或库不明确时，可用适配器支持的查询范围和元数据操作确认，或请用户指定。

请求字段为 `instance_name`、`db_name`、`sql_content` 和 `limit_num`。按业务需要选择列并设置行数；连接验证可运行 `SELECT 1 AS ok`。仅依据本次 POST 的 HTTP 状态和业务响应报告结果。HTTP 200 还需核对业务状态；只有成功响应才能报告实际返回的列、行数和样本。遇到未登录、CSRF 拒绝、权限不足或业务错误时说明具体阻塞，保留原有权限边界。

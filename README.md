# Archery Query

在 Windows 版 Codex 中打开 **Plugins → 使用 Archery 查询数据库 → Settings**。UAT 和 PROD 各自保存一份配置。

1. 在 UAT 或 PROD 分组填写自己的 Keycloak 用户名。
2. 点击该环境的密码按钮，输入并保存现有 Keycloak 密码。密码由当前 Windows 用户的 DPAPI 保护。
3. 如果需要设置或修改 Keycloak 账号密码，点击弹窗内的密码管理按钮，在系统默认浏览器中完成修改，再回到插件保存新密码。

配置后可输入「列出 UAT 中我能查询的实例」，或指定实例、数据库和只读 SQL。Archery 服务端处理授权码和 OAuth 令牌。插件通过会话 Cookie 和 CSRF 令牌提交查询，会话过期后重新登录一次。

本机 Python 依赖列在插件目录的 `requirements.txt`。如需通过 PowerShell 配置，可在同一目录运行 `.\configure.ps1 -Environment uat`。

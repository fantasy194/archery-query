# Archery Query

Windows 本机使用。安装插件后，在插件目录用 PowerShell 运行以下命令配置 UAT。生产环境单独运行，将 uat 改为 prod。

~~~powershell
python -m pip install -r requirements.txt
.\configure.ps1 -Environment uat
~~~

首次配置时按提示填写 Archery 地址和 Keycloak realm 地址。脚本会显示对应的 Keycloak 账号管理链接。用户名和受 Windows DPAPI 保护的密码保存在当前用户的 Codex 配置目录中。

查询通过 Archery 的授权码回调建立会话。OIDC 客户端及密钥由 Archery 服务端配置，Access Token 和 Refresh Token 的交换由该服务端负责。插件在内存中保存会话和 CSRF 令牌，会话过期后重新登录一次。需要交互式 MFA 或修改密码时，插件会报告登录未完成。

配置后可在 Codex 中输入「列出 UAT 中我能查询的实例」，或指定实例、库和只读 SQL。技能中列出了各查询工具的参数。

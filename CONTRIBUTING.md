# 参与开发

感谢帮助改进 Montage。开始前阅读 [开发指南](docs/DEVELOPMENT.md) 与 [架构说明](docs/ARCHITECTURE.md)。

1. 为一个明确的问题或功能建立分支，保持提交范围小。涉及数据结构时新增 Alembic 迁移，并说明旧数据如何升级。
2. 修改 API 时同步更新 `montage/packages/contracts/` 和对应测试。
3. 运行相关 Python、Node 和页面测试；界面修改还需人工检查。PR 中写清修改原因、验证步骤与未覆盖的环境。
4. 不提交用户数据库、图片收件箱、浏览器资料、Cookie、API 密钥、真实备份或包含个人信息的日志。测试使用仓库内的离线 fixture 或自行构造的无敏感数据。

安全问题请先按 [SECURITY.md](SECURITY.md) 私下报告，不要在公开 Issue 中粘贴可复用的登录信息。

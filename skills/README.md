# 安装策略编写技能

1. 从 https://github.com/ChiruMori/easy_quant 的 master 分支下载 skills/strategy_write 整个目录，可使用 git sparse-checkout。复制到当前 Agent 的个人技能目录，Codex 默认为 ~/.codex/skills/strategy_write。已存在时先询问用户。
2. 确认 SKILL.md、template.py、example.py、lib_api.md、factor_list.md、verify.py、cases.json 在同一级。报告安装路径，重新加载技能或开启新会话，用“使用 strategy-write 帮我设计一个均线策略”验证。应先询问缺少的交易规则。安装无需提供密钥或登录交易账户。
3. 提醒用户，技能包不含平台运行时。实际编写前确认能取得与部署版本一致的项目源码、Python 和 uv。在项目根目录使用 uv sync --project backend 准备依赖，之后按 SKILL.md 使用 --offline 运行验证。没有可用运行时时只讨论设计，不交付未经验证的代码。

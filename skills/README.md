# 安装策略编写技能

从 https://github.com/ChiruMori/easy_quant 的 master 分支下载 skills/strategy_write 整个目录（技能名 strategy-write）（可用 git sparse-checkout）。把该目录复制到当前 Agent 的个人技能目录，Codex 默认为 ~/.codex/skills/strategy_write。已有同名目录时先询问用户。确认 SKILL.md、template.py、example.py、lib_api.md、factor_list.md 都在同一级，报告安装路径。重新加载技能或开启新会话，用“使用 strategy-write 编写均线策略”验证。无需运行策略、提供密钥或登录交易账户。

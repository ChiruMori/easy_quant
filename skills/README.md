# 安装 strategy-write

只下载技能包即可。安装期间需要读取文件，安装后的模拟验证可完全断网。

1. 若从研究概览复制提示词，使用提示词中 README 地址的同一仓库和版本。把地址末尾的 skills/README.md 换成 frontend/public/strategy-write.zip，下载并检查 ZIP。默认发布版为 [strategy-write.zip](https://raw.githubusercontent.com/ChiruMori/easy_quant/master/frontend/public/strategy-write.zip)。若已有本地 ZIP，直接使用。
2. 解压后将整个 strategy-write 文件夹复制到 Agent 的技能目录，Codex 默认为 ~/.codex/skills/strategy-write。避免双层同名目录，已有同名技能时先确认是否替换。确保根目录有 SKILL.md，并保留 assets、references、scripts。
3. 在技能目录中用本机 Python 3.10 或更新版本运行 python -I -S scripts/verify.py，确认七行 PASS。若没有 Python，应说明未验证。无需安装其他包、下载平台仓库、登录或提供密钥。
4. 报告路径和验证结果，重新加载技能或开启新会话。输入“使用 strategy-write 帮我设计一个均线策略”。Agent 应先询问缺少的交易规则，再按约定用自编 mock 验证，最后交付源码、参数和局限。

仅运行已审阅的代码。离线检查覆盖接口调用与示例分支，真实数据与策略表现需要另行在平台验证。

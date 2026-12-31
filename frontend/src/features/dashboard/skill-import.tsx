import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"

const revision = import.meta.env.VITE_SKILL_REF || "master"
const prompt = `请读取 https://raw.githubusercontent.com/ChiruMori/easy_quant/${revision}/skills/README.md ，按说明从同一版本安装并验证 strategy-write 技能。`
export function SkillImport() {
  const [status, setStatus] = useState("")
  return (
    <Dialog onOpenChange={() => setStatus("")}>
      <DialogTrigger asChild>
        <Button variant="outline">导入 SKILL</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>导入策略编写 SKILL</DialogTitle>
          <DialogDescription>
            选择一种方式，把策略模板、因子和库函数说明导入 Agent。
          </DialogDescription>
        </DialogHeader>
        <h3 className="font-medium">让 Agent 安装</h3>
        <p className="text-sm break-all select-all">{prompt}</p>
        <Button
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(prompt)
              setStatus("已复制，请粘贴到 Agent 对话中。")
            } catch {
              setStatus("复制失败，请手动选中上方提示词并复制。")
            }
          }}
        >
          复制提示词
        </Button>
        <span role="status" className="text-sm">
          {status}
        </span>
        <h3 className="font-medium">手动安装</h3>
        <p className="text-sm">
          离线验证需 Python 3.10 或更高版本。解压 ZIP，将整个 strategy-write 文件夹放入 Agent
          的技能目录（Codex 为 ~/.codex/skills/），重新打开会话并输入“使用 strategy-write
          编写均线策略”。
        </p>
        <Button variant="outline" asChild>
          <a href="/strategy-write.zip" download>
            下载 SKILL
          </a>
        </Button>
      </DialogContent>
    </Dialog>
  )
}

import { Link } from "react-router-dom"

import type { Industry } from "./api"

export function industryLevels(sector?: Industry) {
  return [
    { level: "一级", code: sector?.code, name: sector?.name },
    { level: "二级", code: sector?.secondCode, name: sector?.second },
    { level: "三级", code: sector?.thirdCode, name: sector?.third },
  ]
}

export function IndustryLink({
  name,
  code,
  current,
}: {
  name?: string | null
  code?: string | null
  current?: string | null
}) {
  if (!name) return <>—</>
  if (!code || code === current) return <>{name}</>
  return (
    <Link
      className="font-medium text-blue-600 hover:underline dark:text-blue-400"
      to={"/market?industry=" + encodeURIComponent(code)}
    >
      {name}
    </Link>
  )
}

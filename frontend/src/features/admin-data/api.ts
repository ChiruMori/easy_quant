import { useQuery } from "@tanstack/react-query"

import { apiRequest } from "@/lib/api/client"

import type {
  Acquisition,
  DailyBar,
  Dataset,
  ImportPreview,
  Instrument,
  MarketDataCoverage,
} from "./types"

export function useDatasets() {
  return useQuery({
    queryKey: ["admin", "datasets"],
    queryFn: () => apiRequest<Dataset[]>("/admin/market-data/datasets"),
    select: (rows) => rows.map((row) => ({ ...row, sources: row.sources ?? [] })),
  })
}

export function useMarketDataCoverage(params: {
  page: number
  search?: string
  status?: string
  after?: string
  before?: string
  instrument_type?: "stock"
}) {
  const query = new URLSearchParams({ page: String(params.page), page_size: "50" })
  if (params.instrument_type) query.set("instrument_type", params.instrument_type)
  if (params.search) query.set("search", params.search)
  if (params.status) query.set("status", params.status)
  if (params.after) query.set("after", params.after)
  if (params.before) query.set("before", params.before)
  return useQuery({
    queryKey: ["admin", "market-data", "coverage", params],
    queryFn: () =>
      apiRequest<MarketDataCoverage>(`/admin/market-data/coverage?${query.toString()}`),
  })
}

export const getAcquisition = (id: string) =>
  apiRequest<Acquisition>(`/admin/market-data/acquisitions/${id}`)

export const getInstrument = (symbol: string) =>
  apiRequest<Instrument>(`/market-data/instruments/${encodeURIComponent(symbol)}`)

export type FundamentalRecord = Record<string, unknown> & {
  record_key: string
  report_period?: string
  report_type?: string
  source?: string
  available_at: string
  raw_fields?: Record<string, unknown>
  field_labels?: Record<string, string>
}
export interface FundamentalsOverview {
  symbol: string
  as_of: string
  fields: Record<string, { label: string; unit: string }>
  datasets: { key: string; name: string; count: number }[]
}
export const getFundamentals = (symbol: string) =>
  apiRequest<FundamentalsOverview>(
    `/market-data/instruments/${encodeURIComponent(symbol)}/fundamentals`,
  )
export const getReportSeries = (symbol: string, dataset: string, source: string) =>
  apiRequest<{ items: FundamentalRecord[]; source: string; sources: string[]; as_of: string }>(
    `/market-data/instruments/${encodeURIComponent(symbol)}/reports/${encodeURIComponent(dataset)}?source=${encodeURIComponent(source)}`,
  )
export const getFundamentalRecords = (symbol: string, dataset: string, page: number) =>
  apiRequest<{ items: FundamentalRecord[]; total: number; page: number; page_size: number }>(
    `/market-data/instruments/${encodeURIComponent(symbol)}/fundamentals/${encodeURIComponent(dataset)}?page=${page}&page_size=5`,
  )

export const updateInstrumentStatus = (
  symbol: string,
  status: "active" | "suspended",
  reason: string,
) =>
  apiRequest<Instrument>(`/admin/market-data/instruments/${symbol}/status`, {
    method: "PUT",
    body: JSON.stringify({ status, reason }),
  })

export const getInstrumentDailyBars = (
  symbol: string,
  startDay?: string,
  endDay?: string,
  adjustment: "raw" | "qfq" | "hfq" = "raw",
) => {
  const query = new URLSearchParams()
  query.set("history", startDay || endDay ? "all" : "decade")
  query.set("adjustment", adjustment)
  if (startDay) query.set("start_day", startDay)
  if (endDay) query.set("end_day", endDay)
  return apiRequest<DailyBar[]>(
    `/market-data/instruments/${encodeURIComponent(symbol)}/daily-bars?${query.toString()}`,
  )
}

export function startAcquisition(
  datasetKey: string,
  force = false,
  range?: { symbols?: string[]; start_day?: string; end_day?: string },
) {
  return apiRequest<Acquisition>("/admin/market-data/acquisitions", {
    method: "POST",
    body: JSON.stringify({ dataset_key: datasetKey, force, ...range }),
  })
}

export function updateDatasetSources(
  datasetKey: string,
  sourceKeys: string[],
  enabledKeys: string[],
) {
  return apiRequest<Dataset>(`/admin/market-data/datasets/${datasetKey}/sources`, {
    method: "PUT",
    body: JSON.stringify({ source_keys: sourceKeys, enabled_keys: enabledKeys }),
  })
}

export function previewImport(file: File, datasetKey = "daily-bars") {
  const body = new FormData()
  body.set("file", file)
  body.set("dataset_key", datasetKey)
  return apiRequest<ImportPreview>("/admin/market-data/imports/preview", { method: "POST", body })
}

export function commitImport(previewId: string) {
  return apiRequest<{ status: string; rows: number; overwritten: number }>(
    "/admin/market-data/imports/commit",
    {
      method: "POST",
      body: JSON.stringify({ preview_id: previewId }),
    },
  )
}

export interface IndexCoverage {
  symbol: string
  name: string
  exchange: string
  tradable: false
  adjustment: "none"
  first_trading_day: string | null
  last_trading_day: string | null
  record_count: number
  sync_status: string
}
export const listIndices = (page = 1, search = "", etf = false) =>
  apiRequest<{
    items: IndexCoverage[]
    page_size?: number
    total?: number
    recommended_end_day: string
    calendar_estimated: boolean
  }>(
    "/admin/market-data/indices?" +
      new URLSearchParams({ page: String(page), search, instrument_type: etf ? "etf" : "index" }),
  )
export function useIndustries(enabled = true, industry?: string | null) {
  return useQuery({
    queryKey: ["market-industries", industry ?? null],
    queryFn: () =>
      apiRequest<
        Record<
          string,
          {
            name: string
            code: string
            security: string
            tags?: { name: string; code: string; kind: string }[]
            second?: string
            third?: string
            extra?: number
          }
        >
      >("/market-data/industries" + (industry ? "?industry=" + encodeURIComponent(industry) : "")),
    staleTime: 300000,
    enabled,
  })
}

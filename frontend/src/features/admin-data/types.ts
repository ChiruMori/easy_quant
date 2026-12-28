export interface Dataset {
  key: string
  name: string
  description: string
  sources: Array<{
    key: string
    name: string
    enabled: boolean
    calls?: number
    successes?: number
    latest?: boolean
    last_success?: boolean
  }>
}

export interface Acquisition {
  failed_symbols?: Array<{ symbol: string; message: string }>
  id: string
  dataset_key: string
  force: boolean
  status: string
  symbols?: string[]
  source?: string
  record_count?: number
  new_record_count?: number
  message?: string
  attempts?: Array<{
    symbol?: string
    source_key: string
    attempt: number
    status: string
    message?: string
  }>
}

export interface ImportPreview {
  preview_id: string | null
  valid: boolean
  rows: number
  issues: Array<{ row: number; field: string; message: string }>
}

export interface MarketDataCoverage {
  instrument_count: number
  recommended_end_day: string
  calendar_estimated: boolean
  total: number
  page: number
  page_size: number
  next_cursor: string | null
  previous_cursor: string | null
  items: Array<{
    symbol: string
    name: string
    exchange: string
    listed_on: string | null
    status: "active" | "suspended" | "delisted"
    last_close?: string | null
    previous_close?: string | null
    first_trading_day: string | null
    last_trading_day: string | null
    record_count: number
    sync_status: "完全同步" | "部分同步" | "数据不足" | "未同步" | "已停牌" | "已退市" | "数据落后"
    freshness_status: "updated" | "stale" | "not_updated" | "suspended" | "delisted"
    updated: boolean
    stale: boolean
    publication_pending?: boolean
    previous_trading_day: string
    recommended_end_day: string
  }>
}

export interface Instrument {
  price_coverage?: { start: string; end: string; issues: number; events: number } | null
  symbol: string
  name: string
  exchange: string
  listed_on: string | null
  status: string
}

export interface DailyBar {
  symbol: string
  trading_day: string
  open: string
  high: string
  low: string
  close: string
  volume: string
}

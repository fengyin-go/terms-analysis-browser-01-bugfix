import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ============================================================
// AI 业务 API
// ============================================================
export async function aiExtract(text: string, docId: string = '') {
  const response = await request('/api/ai/extract', {
    method: 'POST',
    body: JSON.stringify({ text, doc_id: docId }),
  })
  return await response.json()
}

export type ExtractionRun = {
  run_no: number
  doc_id: string
  source_draft: string
  source_text: string
  fields: { 字段名称: string; 提取值: string; 置信度: string; 登记编号: string; status: string; 冲突来源: string }[]
}

export async function aiExtractionRuns(docId?: string): Promise<{ runs: ExtractionRun[] }> {
  const query = docId ? `?doc_id=${encodeURIComponent(docId)}` : ''
  const response = await request(`/api/ai/extraction-runs${query}`)
  if (!response.ok) throw new Error('提取运行记录读取失败')
  return await response.json()
}

export type ReviewGroup = {
  合同编号: string
  提取运行号: number
  来源草案: string
  待核项: number
  已确认项: number
  金额待核: boolean
  字段: string[]
  复核记录: number[]
}

export async function aiReviewGroups(): Promise<{ groups: ReviewGroup[] }> {
  const response = await request('/api/ai/review-groups')
  if (!response.ok) throw new Error('复核分组读取失败')
  return await response.json()
}

export async function aiBatchExtract(texts: string[]) {
  const response = await request('/api/ai/batch-extract', {
    method: 'POST',
    body: JSON.stringify({ texts }),
  })
  return await response.json()
}

export async function aiExtractionStats() {
  const response = await request('/api/ai/extraction-stats')
  return await response.json()
}

export async function aiSubmitReview(reviewId: number, reviewer: string, correctedValue: string, comment: string = '', action: 'confirm' | 'hold' = 'confirm') {
  const response = await request('/api/ai/review-submit', {
    method: 'POST',
    body: JSON.stringify({ review_id: reviewId, reviewer, corrected_value: correctedValue, comment, action }),
  })
  return await response.json()
}

export async function aiHoldReview(reviewId: number, reviewer: string = '', comment: string = '') {
  const response = await request('/api/ai/review-hold', {
    method: 'POST',
    body: JSON.stringify({ review_id: reviewId, reviewer, comment }),
  })
  return await response.json()
}

export async function aiReviewStats() {
  const response = await request('/api/ai/review-stats')
  return await response.json()
}

export async function aiFieldCoverage() {
  const response = await request('/api/ai/field-coverage')
  return await response.json()
}

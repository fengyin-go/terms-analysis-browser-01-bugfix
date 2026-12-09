<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button v-if="meta.key === 'extract'" class="btn accent" data-testid="ai-extract-open" type="button" @click="showAiPanel = !showAiPanel">
          {{ showAiPanel ? '收起AI面板' : 'AI智能提取' }}
        </button>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <!-- AI 智能提取面板 -->
    <section v-if="showAiPanel && meta.key === 'extract'" class="ai-panel" data-testid="ai-panel">
      <div class="ai-row">
        <div class="ai-input-box">
          <h4>合同要素智能提取</h4>
          <textarea v-model="aiText" rows="6" placeholder="粘贴合同文本，AI自动提取关键字段…" data-testid="ai-text-input"></textarea>
          <div class="ai-actions">
            <input v-model="aiDocId" placeholder="合同编号（可选）" class="ai-doc-input" data-testid="ai-doc-input" />
            <!-- 旧提取未返回时仍可改合同号/文本并发起新提取，按钮不再被单次请求卡死 -->
            <button class="btn primary" :disabled="!aiText.trim()" @click="doAiExtract" data-testid="ai-extract-btn">
              {{ aiCurrentPending ? '本次提取中…' : '智能提取' }}<span v-if="aiInFlight > 0">（在途 {{ aiInFlight }}）</span>
            </button>
            <button class="btn" :disabled="!aiText.trim()" @click="doAiBatchExtract" data-testid="ai-batch-btn">
              批量提取
            </button>
          </div>

          <!-- 当前面板合同对应的最近一次提取结果；横幅标明归属合同与提取运行号 -->
          <div v-if="aiResult" class="ai-result" data-testid="ai-result">
            <div v-if="isSingleRun" class="ai-result-banner" data-testid="ai-result-banner">
              <span>归属合同编号：<strong data-testid="ai-result-doc">{{ aiResult.doc_id || '（未填写）' }}</strong></span>
              <span>提取运行号：<strong data-testid="ai-result-run">{{ aiResult.run_no }}</strong></span>
              <span>来源草案：<strong>草案R{{ aiResult.run_no }}</strong></span>
              <span v-if="aiCurrentPending" class="ai-live-tag">新请求进行中，本结果保持不动</span>
            </div>
            <template v-if="aiResult.fields">
              <h4>提取结果 ({{ aiResult.statistics?.extracted }} / {{ aiResult.statistics?.total_fields }} 字段)</h4>
              <div class="ai-field-grid">
                <div v-for="(field, name) in aiResult.fields" :key="name" class="ai-field-item" :class="{ 'ai-low': field.is_low_confidence }">
                  <span class="ai-field-name">{{ name }}</span>
                  <span class="ai-field-value">{{ field.value || '—' }}</span>
                  <span class="ai-field-conf">{{ (field.confidence * 100).toFixed(0) }}%</span>
                  <span v-if="field.is_low_confidence" class="ai-low-badge">低</span>
                </div>
              </div>
            </template>
            <div v-else-if="aiResult.batch" class="ai-batch" data-testid="ai-batch-result">
              <h4>批量提取完成（共 {{ aiResult.batch.total }} 份）</h4>
              <div v-for="item in aiResult.batch.results" :key="item.index" class="ai-batch-item">
                <strong>合同 {{ item.index + 1 }}</strong>
                <span>已提取 {{ item.extracted }} 字段 / 低置信 {{ item.low_confidence }}</span>
                <span class="ai-muted">{{ item.text_preview }}…</span>
              </div>
            </div>
            <div v-if="isSingleRun && aiResult.review_created" class="ai-review-note">
              已按运行号 R{{ aiResult.run_no }} 创建 {{ aiResult.review_ids?.length || 0 }} 条逐字段人工复核
            </div>

            <!-- 逐字段人工复核：确认值只回写本运行号本草案的提取记录 -->
            <div v-if="aiPendingReviews.length" class="ai-review-list" data-testid="ai-review-list">
              <h5>待人工复核字段（可逐字段确认，或整份草案留待后续确认）</h5>
              <div v-for="item in aiPendingReviews" :key="item.review_id" class="ai-review-card" :data-testid="`review-card-${item.review_id}`">
                <div class="ai-review-head">
                  <strong>{{ item.field }}</strong>
                  <span class="ai-review-code">{{ item.extractCode }}</span>
                  <span v-if="item.amountLocked" class="ai-amount-lock" :data-testid="`amount-locked-${item.review_id}`">金额冲突锁定·禁止确认</span>
                  <span class="ai-review-state" :data-testid="`review-state-${item.review_id}`">{{ item.state }}</span>
                </div>
                <p class="ai-review-evidence">证据：{{ item.evidence || '—' }}</p>
                <div class="ai-review-form">
                  <input v-model="item.reviewer" placeholder="复核人员" :data-testid="`review-reviewer-${item.review_id}`" />
                  <input v-model="item.corrected" placeholder="确认/纠正值" :data-testid="`review-value-${item.review_id}`" />
                  <button class="btn primary sm" type="button" :data-testid="`review-confirm-${item.review_id}`" @click="confirmField(item)">确认本字段</button>
                  <button class="btn sm" type="button" :data-testid="`review-hold-${item.review_id}`" @click="holdField(item)">留待确认</button>
                </div>
                <p v-if="item.message" class="ai-review-msg" :class="{ 'error-text': item.failed }" :data-testid="`review-message-${item.review_id}`">{{ item.message }}</p>
              </div>
            </div>
          </div>
          <p v-if="aiError" class="error-text" data-testid="ai-error">{{ aiError }}</p>

          <!-- 并发发起记录：晚回来的旧答复归档在此，仍可查看它自己的实际字段，不会顶替当前合同 -->
          <div class="ai-run-history" data-testid="ai-run-history">
            <h5>提取发起记录（按请求归档，旧答复不覆盖新合同）</h5>
            <p v-if="!aiRuns.length" class="ai-muted">暂无发起记录</p>
            <div
              v-for="item in aiRuns"
              :key="item.token"
              class="ai-run-item"
              :class="{ 'ai-run-stale': item.state === '旧请求已归档', 'ai-run-live': item.state === '进行中' }"
              :data-testid="`ai-run-item-${item.token}`"
              :data-state="item.state"
            >
              <button class="link" type="button" :disabled="!item.result" @click="inspectRun(item)">
                #{{ item.token }} · 合同 {{ item.docId || '（未填写）' }}
              </button>
              <span class="ai-run-meta">
                {{ item.state }}<template v-if="item.runNo !== null"> · 运行号 R{{ item.runNo }}</template> · {{ item.at }}
              </span>
            </div>
          </div>

          <!-- 归档发起记录的实际字段查看区 -->
          <div v-if="aiInspect" class="ai-run-inspect" data-testid="ai-run-inspect">
            <div class="ai-result-banner">
              <span>归档记录归属合同：<strong :data-testid="`ai-inspect-doc-${aiInspect.token}`">{{ aiInspect.docId || '（未填写）' }}</strong></span>
              <span>提取运行号：<strong>R{{ aiInspect.runNo }}</strong></span>
              <button class="btn ghost sm" type="button" @click="aiInspect = null">关闭查看</button>
            </div>
            <div class="ai-field-grid">
              <div v-for="(field, name) in aiInspect.result.fields" :key="name" class="ai-field-item" :class="{ 'ai-low': field.is_low_confidence }">
                <span class="ai-field-name">{{ name }}</span>
                <span class="ai-field-value">{{ field.value || '—' }}</span>
                <span class="ai-field-conf">{{ (field.confidence * 100).toFixed(0) }}%</span>
              </div>
            </div>
          </div>
        </div>
        <div class="ai-stats-box">
          <h4>提取统计</h4>
          <div v-if="aiResult?.statistics" class="ai-stats-cards">
            <div class="ai-stat-card"><span>总字段</span><strong>{{ aiResult.statistics.total_fields }}</strong></div>
            <div class="ai-stat-card"><span>已提取</span><strong>{{ aiResult.statistics.extracted }}</strong></div>
            <div class="ai-stat-card"><span>低置信</span><strong class="text-warn">{{ aiResult.statistics.low_confidence }}</strong></div>
            <div class="ai-stat-card"><span>缺失</span><strong class="text-danger">{{ aiResult.statistics.missing }}</strong></div>
          </div>
          <button class="btn ghost sm" @click="loadCoverage" data-testid="ai-load-coverage">加载覆盖率</button>
          <div v-if="coverageData?.field_coverage" class="ai-coverage">
            <div v-for="(info, field) in coverageData.field_coverage" :key="field" class="ai-cov-row">
              <span>{{ field }}</span>
              <span>{{ (info.extraction_rate * 100).toFixed(0) }}%</span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import {
  aiBatchExtract,
  aiExtract,
  aiFieldCoverage,
  aiHoldReview,
  aiSubmitReview,
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

type PendingReview = {
  review_id: number
  field: string
  extractCode: string
  evidence: string
  amountLocked: boolean
  reviewer: string
  corrected: string
  state: string
  message: string
  failed: boolean
}

type RunRecord = {
  token: number
  docId: string
  at: string
  state: string
  runNo: number | null
  result: any | null
  error: string
}

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

// ============================================================
// AI 智能提取面板状态与方法
//
// 并发模型：每次点击都拿到递增的请求序号 token 与提交瞬间的合同号/文本快照。
// 晚回来的旧响应只进入「发起记录」归档，绝不覆盖当前面板合同的结果区。
// ============================================================
const showAiPanel = ref(false)
const aiText = ref('')
const aiDocId = ref('')
const aiInFlight = ref(0)
const aiResult = ref<any>(null)
const aiError = ref('')
const coverageData = ref<any>(null)
const aiRuns = ref<RunRecord[]>([])
const aiInspect = ref<RunRecord | null>(null)
const aiPendingReviews = ref<PendingReview[]>([])
let aiRequestSeq = 0

const aiCurrentPending = computed(() => aiRuns.value.some((item) => item.state === '进行中' && item.token === aiRequestSeq))
// 单次提取返回 fields + run_no；批量提取返回 { batch }，两者渲染结构不同。
const isSingleRun = computed(() => Boolean(aiResult.value && aiResult.value.run_no && aiResult.value.fields))

function buildPendingReviews(result: any) {
  // 后端按字段返回结构化复核条目，每条自带 review_id/字段/证据/锁定标记，
  // 不依赖两个数组按下标对齐（旧草案被补建复核时也不会错位）。
  const items: any[] = result.review_items || []
  aiPendingReviews.value = items.map((item) => {
    const fieldInfo = result.fields?.[item.field_name] || {}
    const evidence = item.evidence || [
      ...(fieldInfo.keyword_hits || []).slice(0, 2).map((hit: any) => `关键词:${hit.keyword}`),
      ...(fieldInfo.regex_matches || []).slice(0, 2).map((hit: any) => `正则:${hit.matched_value}`),
    ].join(' ')
    return {
      review_id: item.review_id,
      field: item.field_name,
      extractCode: item.extract_code,
      evidence: evidence || '仅上下文推断',
      amountLocked: Boolean(item.amount_locked),
      reviewer: '',
      corrected: item.value || fieldInfo.value || '',
      state: '待核',
      message: '',
      failed: false,
    }
  })
}

async function doAiExtract() {
  const text = aiText.value.trim()
  const docId = aiDocId.value.trim()
  if (!text) return
  const token = ++aiRequestSeq
  aiInFlight.value += 1
  aiError.value = ''
  const record: RunRecord = {
    token,
    docId,
    at: new Date().toLocaleTimeString(),
    state: '进行中',
    runNo: null,
    result: null,
    error: '',
  }
  aiRuns.value.unshift(record)
  try {
    // 提交快照随请求发出；后端为本次提取分配独立运行号，与其它并发请求隔离。
    const result = await aiExtract(text, docId)
    const isCurrent = token === aiRequestSeq
    record.result = result
    record.runNo = result.run_no
    record.state = isCurrent ? '已完成' : '旧请求已归档'
    if (isCurrent) {
      // 只有最新请求能写结果区，旧合同字段不会错位显示到新合同号下。
      aiResult.value = result
      buildPendingReviews(result)
      await reload()
    }
  } catch (error) {
    record.state = '失败'
    record.error = error instanceof Error ? error.message : '提取失败'
    if (token === aiRequestSeq) aiError.value = record.error
  } finally {
    aiInFlight.value -= 1
  }
}

async function doAiBatchExtract() {
  const text = aiText.value.trim()
  if (!text) return
  aiInFlight.value += 1
  aiError.value = ''
  try {
    const texts = aiText.value.split(/合同\s*\d+/).filter((t: string) => t.trim().length > 20)
    if (!texts.length) {
      aiError.value = '请输入至少一份合同文本'
      return
    }
    const result = await aiBatchExtract(texts)
    aiResult.value = { batch: result }
    aiPendingReviews.value = []
  } catch (error) {
    aiError.value = error instanceof Error ? error.message : '批量提取失败'
  } finally {
    aiInFlight.value -= 1
  }
}

async function confirmField(item: PendingReview) {
  item.failed = false
  item.message = ''
  if (!item.reviewer.trim()) {
    item.failed = true
    item.message = '请填写复核人员'
    return
  }
  if (!item.corrected.trim()) {
    item.failed = true
    item.message = '请填写确认值，或改用「留待确认」'
    return
  }
  try {
    const result = await aiSubmitReview(item.review_id, item.reviewer.trim(), item.corrected.trim(), '', 'confirm')
    if (!result.ok) throw new Error(result.message)
    item.state = result.entry?.resubmitted ? '已确认（重复提交仅记一次）' : '已确认'
    item.message = result.entry?.message || '确认值已回写本次提取记录'
    await reload()
  } catch (error) {
    item.failed = true
    item.message = error instanceof Error ? error.message : '复核提交失败'
  }
}

async function holdField(item: PendingReview) {
  item.failed = false
  item.message = ''
  try {
    const result = await aiHoldReview(item.review_id, item.reviewer.trim(), '同合同草案未定论，整组留待后续确认')
    if (!result.ok) throw new Error(result.message)
    item.state = '留待确认'
    item.message = result.message || '已留待后续确认，来源与证据均保留'
    await reload()
  } catch (error) {
    item.failed = true
    item.message = error instanceof Error ? error.message : '留待操作失败'
  }
}

function inspectRun(item: RunRecord) {
  aiInspect.value = item
}

async function loadCoverage() {
  try {
    coverageData.value = await aiFieldCoverage()
  } catch {
    coverageData.value = null
  }
}

watch(showAiPanel, (val) => {
  if (val) {
    loadCoverage()
  }
})

onMounted(reload)
</script>

<style scoped>
.ai-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 16px;
}
.ai-row {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(220px, 1fr);
  gap: 16px;
}
.ai-input-box textarea {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 10px;
  font: inherit;
}
.ai-actions {
  display: flex;
  gap: 8px;
  margin: 10px 0;
  flex-wrap: wrap;
}
.ai-doc-input {
  flex: 1 1 180px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
}
.btn.sm {
  min-height: 32px;
  padding: 4px 10px;
  font-size: 12px;
}
.ai-result {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
  background: #fafbfc;
  margin-top: 8px;
}
.ai-result-banner {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  background: #e6ede7;
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 13px;
  margin-bottom: 10px;
}
.ai-live-tag {
  color: #b45309;
  font-weight: 600;
}
.ai-field-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px;
}
.ai-field-item {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 2px 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 8px;
  background: #fff;
}
.ai-field-item.ai-low {
  border-color: #d97706;
  background: #fffbeb;
}
.ai-field-name {
  color: var(--muted);
  font-size: 12px;
}
.ai-field-value {
  grid-column: 1 / -1;
  font-weight: 600;
  word-break: break-all;
}
.ai-field-conf {
  font-size: 12px;
  color: var(--muted);
}
.ai-low-badge {
  background: #d97706;
  color: #fff;
  border-radius: 4px;
  font-size: 11px;
  padding: 0 5px;
}
.ai-review-note {
  margin-top: 10px;
  color: #175849;
  font-size: 13px;
}
.ai-batch-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 8px;
  margin-bottom: 6px;
  background: #fff;
  font-size: 13px;
}
.ai-review-list {
  margin-top: 14px;
  border-top: 1px dashed var(--border);
  padding-top: 10px;
}
.ai-review-card {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px;
  margin-bottom: 8px;
  background: #fff;
}
.ai-review-head {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
.ai-review-code {
  color: var(--muted);
  font-size: 12px;
}
.ai-amount-lock {
  background: #b42318;
  color: #fff;
  border-radius: 4px;
  padding: 2px 6px;
  font-size: 11px;
}
.ai-review-state {
  margin-left: auto;
  font-size: 12px;
  color: #175849;
}
.ai-review-evidence {
  font-size: 12px;
  color: var(--muted);
  margin: 6px 0;
}
.ai-review-form {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.ai-review-form input {
  flex: 1 1 140px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 6px 8px;
}
.ai-review-msg {
  font-size: 12px;
  margin: 6px 0 0;
}
.ai-run-history {
  margin-top: 14px;
}
.ai-run-history h5 {
  margin: 0 0 8px;
}
.ai-run-item {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
  margin-bottom: 6px;
  background: #fff;
  font-size: 13px;
}
.ai-run-item.ai-run-stale {
  background: #fef3c7;
  border-color: #d97706;
}
.ai-run-item.ai-run-live {
  background: #eff6ff;
}
.ai-run-meta {
  color: var(--muted);
  white-space: nowrap;
}
.ai-muted {
  color: var(--muted);
  font-size: 12px;
}
.ai-run-inspect {
  margin-top: 12px;
  border: 1px solid #d97706;
  border-radius: 8px;
  padding: 12px;
  background: #fffbeb;
}
.ai-stats-box {
  border-left: 1px solid var(--border);
  padding-left: 16px;
}
.ai-stats-cards {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
  margin-bottom: 10px;
}
.ai-stat-card {
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 8px;
  background: #fff;
}
.ai-stat-card span {
  display: block;
  font-size: 12px;
  color: var(--muted);
}
.ai-coverage {
  margin-top: 10px;
  font-size: 12px;
}
.ai-cov-row {
  display: flex;
  justify-content: space-between;
  padding: 3px 0;
}
.text-warn {
  color: #b45309;
}
.text-danger {
  color: #b42318;
}
@media (max-width: 900px) {
  .ai-row {
    grid-template-columns: 1fr;
  }
  .ai-stats-box {
    border-left: none;
    padding-left: 0;
  }
}
</style>

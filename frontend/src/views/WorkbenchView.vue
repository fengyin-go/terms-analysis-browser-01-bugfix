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
            <input v-model="aiDocId" placeholder="合同编号（可选）" class="ai-doc-input" />
            <button class="btn primary" :disabled="!aiText.trim() || aiPending" @click="doAiExtract" data-testid="ai-extract-btn">
              {{ aiPending ? '提取中…' : '智能提取' }}
            </button>
            <button class="btn" :disabled="aiPending" @click="doAiBatchExtract" data-testid="ai-batch-btn">
              批量提取
            </button>
          </div>
          <div v-if="aiResult" class="ai-result">
            <h4>提取结果 ({{ aiResult.statistics?.extracted }} / {{ aiResult.statistics?.total_fields }} 字段)</h4>
            <div class="ai-field-grid">
              <div v-for="(field, name) in aiResult.fields" :key="name" class="ai-field-item" :class="{ 'ai-low': field.is_low_confidence }">
                <span class="ai-field-name">{{ name }}</span>
                <span class="ai-field-value">{{ field.value || '—' }}</span>
                <span class="ai-field-conf">{{ (field.confidence * 100).toFixed(0) }}%</span>
                <span v-if="field.is_low_confidence" class="ai-low-badge">低</span>
              </div>
            </div>
            <div v-if="aiResult.review_created" class="ai-review-note">
              已自动创建人工复核记录
            </div>
          </div>
          <p v-if="aiError" class="error-text">{{ aiError }}</p>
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
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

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
// ============================================================
const showAiPanel = ref(false)
const aiText = ref('')
const aiDocId = ref('')
const aiPending = ref(false)
const aiResult = ref<any>(null)
const aiError = ref('')
const coverageData = ref<any>(null)

async function doAiExtract() {
  aiPending.value = true
  aiError.value = ''
  aiResult.value = null
  try {
    const result = await aiExtract(aiText.value.trim(), aiDocId.value)
    aiResult.value = result
    await reload()
  } catch (error) {
    aiError.value = error instanceof Error ? error.message : '提取失败'
  } finally {
    aiPending.value = false
  }
}

async function doAiBatchExtract() {
  aiPending.value = true
  aiError.value = ''
  try {
    const texts = aiText.value.split(/合同\s*\d+/).filter((t: string) => t.trim().length > 20)
    if (!texts.length) {
      aiError.value = '请输入至少一份合同文本'
      return
    }
    const result = await aiBatchExtract(texts)
    aiResult.value = { batch: result }
  } catch (error) {
    aiError.value = error instanceof Error ? error.message : '批量提取失败'
  } finally {
    aiPending.value = false
  }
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

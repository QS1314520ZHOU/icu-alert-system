<template>
  <div class="similar-cases">
    <!-- 概览行 -->
    <div class="sc-overview-row">
      <div class="sc-stat-card">
        <span class="sc-stat-label">匹配病例</span>
        <span class="sc-stat-value">{{ summary.matched_cases || 0 }}</span>
      </div>
      <div class="sc-stat-card">
        <span class="sc-stat-value">{{ avgSimilarity }}%</span>
        <span class="sc-stat-label">平均相似度</span>
      </div>
      <div class="sc-stat-card">
        <span class="sc-stat-label">数据范围</span>
        <span class="sc-stat-value">{{ summary.data_range || '—' }}</span>
      </div>
      <div class="sc-stat-card">
        <span class="sc-stat-value">{{ comparabilityScore }}%</span>
        <span class="sc-stat-label">可比性评分</span>
      </div>
    </div>

    <!-- 分布图 + 雷达图 -->
    <div class="sc-chart-row">
      <div class="sc-chart-card">
        <h3 class="sc-chart-title">相似病例分布</h3>
        <div ref="scatterRef" class="sc-chart-area"></div>
      </div>
      <div class="sc-chart-card">
        <h3 class="sc-chart-title">特征对比</h3>
        <div ref="radarRef" class="sc-chart-area"></div>
      </div>
    </div>

    <!-- 结局分布 -->
    <div class="sc-chart-row">
      <div class="sc-chart-card">
        <h3 class="sc-chart-title">结局分布</h3>
        <div class="sc-outcome-grid">
          <div class="sc-outcome-item" v-for="oc in outcomes" :key="oc.label">
            <div class="sc-outcome-bar">
              <div class="sc-outcome-fill" :style="{ width: oc.pct + '%' }" :class="`sc-outcome-fill--${oc.level}`"></div>
            </div>
            <span class="sc-outcome-label">{{ oc.label }}</span>
            <span class="sc-outcome-value">{{ oc.pct }}%</span>
          </div>
        </div>
      </div>
      <div class="sc-chart-card">
        <h3 class="sc-chart-title">ICU住院时间分布</h3>
        <div ref="losRef" class="sc-chart-area"></div>
      </div>
    </div>

    <!-- 降级/提示 -->
    <div v-if="fallbackMessage" class="sc-fallback">{{ fallbackMessage }}</div>

    <!-- AI 洞察 -->
    <div v-if="insight" class="sc-insight">
      <h3 class="sc-section-title">历史病例洞察</h3>
      <p class="sc-insight-summary">{{ insight.summary || '—' }}</p>
      <ul v-if="insight.pattern_bullets?.length" class="sc-insight-list">
        <li v-for="(b, i) in insight.pattern_bullets" :key="i">{{ b }}</li>
      </ul>
      <p v-if="insight.caution" class="sc-insight-caution">{{ insight.caution }}</p>
    </div>

    <!-- 相似病例卡片 -->
    <div class="sc-cases-section">
      <h3 class="sc-section-title">相似病例列表</h3>
      <div v-if="!cases.length" class="sc-empty">
        {{ loading ? '正在检索相似病例…' : (fallbackMessage || '未匹配到历史相似病例，可稍后刷新或检查出科数据。') }}
      </div>
      <div v-else class="sc-cases-grid">
        <div v-for="c in cases" :key="c.patient_id" class="sc-case-card">
          <div class="sc-case-header">
            <span class="sc-case-id">{{ c.bed || '—' }}床 {{ c.patient_name || '' }}</span>
            <span class="sc-case-similarity" :class="similarityClass(c.similarity_score)">{{ ((c.similarity_score || 0) * 100).toFixed(0) }}%</span>
          </div>
          <div class="sc-case-body">
            <div class="sc-case-row"><span>年龄</span><span>{{ c.age_years ?? '—' }}岁</span></div>
            <div class="sc-case-row"><span>入科SOFA</span><span>{{ c.initial_sofa ?? '—' }}</span></div>
            <div class="sc-case-row"><span>器官支持</span><span>{{ organSupportText(c) }}</span></div>
            <div class="sc-case-row"><span>主要治疗</span><span>{{ (c.interventions || []).join('、') || '—' }}</span></div>
            <div class="sc-case-row"><span>结局</span><span :class="outcomeClass(c.outcome)">{{ c.outcome || '—' }}</span></div>
          </div>
          <div class="sc-case-footer">
            <button class="sc-case-btn" @click="openWhatIf(c)">What-if</button>
            <button class="sc-case-btn" @click="openCausal(c)">因果推断</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useEmbedBridge } from '../../../composables/useEmbedBridge'
import { getPatientSimilarCaseOutcomes } from '../../../api'

const route = useRoute()
const patientId = computed(() => String(route.params.patientId || ''))

const { sendUpdateTitle, sendNavigateModule, sendReportError } = useEmbedBridge({
  moduleKey: 'similar-cases',
  targetOrigin: window.location.origin,
  onPatientContextChanged: () => loadData(),
  onRefresh: () => loadData(),
})

const loading = ref(false)
const reviewData = ref<any>(null)

const summary = computed(() => reviewData.value?.summary || {})
const cases = computed(() => reviewData.value?.cases || [])
const avgSimilarity = computed(() => {
  const cs = cases.value
  if (!cs.length) return 0
  const avg = cs.reduce((s: number, c: any) => s + (c.similarity_score || c.similarity || 0), 0) / cs.length
  return ((avg * 100) || 0).toFixed(0)
})
function organSupportText(c: any) {
  const parts: string[] = []
  if (c.vent_used) parts.push('机械通气')
  if (c.crrt_used) parts.push('CRRT')
  if (c.vasopressor_used) parts.push('血管活性药')
  return parts.join('、') || '—'
}
const comparabilityScore = computed(() => {
  return summary.value?.comparability_score ? (summary.value.comparability_score * 100).toFixed(0) : '—'
})

const outcomes = computed(() => {
  const oc = summary.value?.outcomes || summary.value?.outcome_distribution || {}
  const total = Object.values(oc).reduce((s: number, n: any) => s + (Number(n) || 0), 0) || 1
  const rows = [
    { label: '好转出科', key: '好转出科' },
    { label: '已出院', key: '已出院' },
    { label: '自动出院', key: '自动出院' },
    { label: '死亡', key: '死亡' },
  ]
  return rows.map((r) => {
    const n = Number((oc as any)[r.key] ?? 0) || 0
    const pct = Math.round((n / total) * 100)
    return { label: r.label, pct, level: r.key === '死亡' ? 'bad' : r.key === '好转出科' ? 'good' : 'warn' }
  })
})

const fallbackMessage = computed(() => String(summary.value?.fallback_message || '').trim())
const insight = computed(() => reviewData.value?.historical_case_insight || null)

function similarityClass(s: number) {
  if (s >= 0.8) return 'sc-sim-high'
  if (s >= 0.6) return 'sc-sim-medium'
  return 'sc-sim-low'
}

function outcomeClass(o: string) {
  const s = String(o || '').toLowerCase()
  if (s.includes('死亡') || s.includes('death')) return 'sc-outcome-bad'
  if (s.includes('恢复') || s.includes('recovery')) return 'sc-outcome-good'
  return ''
}

function openWhatIf(_c: any) {
  sendNavigateModule('what-if', patientId.value)
}

function openCausal(_c: any) {
  sendNavigateModule('causal-inference', patientId.value)
}

async function loadData() {
  if (!patientId.value) return
  loading.value = true
  try {
    const res = await getPatientSimilarCaseOutcomes(patientId.value, 10)
    reviewData.value = res.data?.review || null
  } catch (e: any) {
    sendReportError('LOAD_FAILED', e?.message || '加载相似病例失败')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  sendUpdateTitle('相似病例')
  loadData()
})

// 直接渲染模式下组件会被复用：切换患者时路由参数变化需手动重载
watch(patientId, (id, prev) => {
  if (id && id !== prev) loadData()
})
</script>

<style scoped>.similar-cases { display: flex; flex-direction: column; gap: 16px }
.sc-overview-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px }
.sc-stat-card { background: var(--color-bg-surface, #FFFFFF); border-radius: var(--radius-lg, 10px); padding: 14px 16px; border: 1px solid var(--color-border, #E5E7EB); display: flex; flex-direction: column; align-items: center; gap: 4px }
.sc-stat-value  {  font-size: var(--text-metric-key, 26px); font-weight: 700; font-family: var(--font-digit, monospace); color: var(--color-primary, #2F6FED) ; font-variant-numeric: tabular-nums }
.sc-stat-label { font-size: var(--text-caption, 12px); color: var(--color-text-secondary, #4B5563) }
.sc-chart-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px }
.sc-chart-card { background: var(--color-bg-surface, #FFFFFF); border-radius: var(--radius-lg, 10px); padding: 16px; border: 1px solid var(--color-border, #E5E7EB) }
.sc-chart-title { margin: 0 0 12px; font-size: var(--text-body, 13px); font-weight: 600 }
.sc-chart-area { height: 260px }

/* 结局 */ .sc-outcome-grid { display: flex; flex-direction: column; gap: 12px; padding: 8px 0 }
.sc-outcome-item { display: grid; grid-template-columns: 1fr 80px 50px; align-items: center; gap: 8px }
.sc-outcome-bar { height: 8px; background: var(--color-bg-inset, #E9EEF5); border-radius: var(--radius-tag, 4px); overflow: hidden }
.sc-outcome-fill { height: 100%; border-radius: var(--radius-tag, 4px); transition: width 0.6s ease }
.sc-outcome-fill--good { background: var(--color-normal, #12A66A) }
.sc-outcome-fill--warn { background: var(--color-warning, #B54708) }
.sc-outcome-fill--bad { background: var(--color-danger, #D92D20) }
.sc-outcome-label { font-size: var(--text-caption, 12px); color: var(--color-text-secondary, #4B5563) }
.sc-outcome-value  {  font-size: var(--text-body, 13px); font-weight: 600; font-family: var(--font-digit, monospace); text-align: right ; font-variant-numeric: tabular-nums }

/* 病例卡片 */ .sc-section-title { margin: 0 0 12px; font-size: var(--text-body, 13px); font-weight: 600 }
.sc-cases-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px }
.sc-case-card { background: var(--color-bg-surface, #FFFFFF); border-radius: var(--radius-lg, 10px); border: 1px solid var(--color-border, #E5E7EB); overflow: hidden }
.sc-case-header { display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; background: var(--color-bg-surface-secondary, #F1F4F8); border-bottom: 1px solid var(--color-border, #E5E7EB) }
.sc-case-id { font-size: var(--text-body, 13px); font-weight: 600; font-family: var(--font-mono, monospace) }
.sc-case-similarity  {  font-size: var(--text-body, 13px); font-weight: 700; font-family: var(--font-digit, monospace) ; font-variant-numeric: tabular-nums }
.sc-sim-high { color: var(--color-normal, #12A66A) }
.sc-sim-medium { color: var(--color-warning, #B54708) }
.sc-sim-low { color: var(--color-text-tertiary, #9CA3AF) }
.sc-case-body { padding: 10px 14px; display: flex; flex-direction: column; gap: 6px }
.sc-case-row { display: flex; justify-content: space-between; font-size: var(--text-caption, 12px) }
.sc-case-row span:first-child { color: var(--color-text-secondary, #4B5563) }
.sc-case-row span:last-child { font-weight: 500 }
.sc-outcome-good { color: var(--color-normal, #12A66A) }
.sc-outcome-bad { color: var(--color-danger, #D92D20) }
.sc-case-footer { display: flex; gap: 8px; padding: 8px 14px 12px }
.sc-case-btn { flex: 1; padding: 6px; font-size: var(--text-caption, 12px); border: 1px solid var(--color-border, #E5E7EB); border-radius: var(--radius-tag, 4px); background: var(--color-bg-surface, #FFFFFF); cursor: pointer; transition: all 0.15s }
.sc-case-btn:hover { background: var(--color-primary-bg, #E8F0FE); border-color: var(--color-primary, #2F6FED); color: var(--color-primary, #2F6FED) }

@media (max-width: 1200px) {.sc-chart-row { grid-template-columns: 1fr }
.sc-overview-row { grid-template-columns: repeat(2, 1fr) }

}


.sc-fallback { font-size: 12px; color: var(--color-warning, #B54708); margin-bottom: 4px }
.sc-insight { background: var(--color-bg-surface-secondary, #F1F4F8); border-radius: 8px; padding: 12px 14px; margin-bottom: 8px }
.sc-insight-summary { margin: 6px 0; font-size: 13px; line-height: 1.6 }
.sc-insight-list { margin: 4px 0; padding-left: 18px; font-size: 12px; line-height: 1.7; color: var(--color-text-secondary, #4B5563) }
.sc-insight-caution { margin: 6px 0 0; font-size: 12px; color: var(--color-text-tertiary, #9CA3AF) }
.sc-empty { padding: 24px; text-align: center; color: var(--color-text-tertiary, #9CA3AF); font-size: 13px }
</style>


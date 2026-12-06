<template>
  <div class="overview">
    <!-- ====== 顶部信息带：标题 + 单行 KPI（对齐公司病区概览，第一屏尽量留给床位卡片） ====== -->
    <header class="top-bar">
      <div class="summary-row">
        <h1 class="ov-title">患者总览</h1>
        <div class="sum-block sum-block--total">
          <span class="sum-val">{{ filteredPatients.length }}</span>
          <span class="sum-lbl">在科</span>
        </div>
        <div v-if="refreshing && !loading" class="sum-sync">
          <span class="sum-sync-dot"></span>
          <span>后台同步中</span>
        </div>
        <div class="sum-divider"></div>
        <div class="sum-block sum-block--critical clickable" :class="{ chosen: alertFilter === 'critical' }"
             @click="toggleAlert('critical')">
          <span class="sum-dot dot-crit"></span>
          <span class="sum-val">{{ criticalCount }}</span>
          <span class="sum-lbl">危重</span>
        </div>
        <div class="sum-block sum-block--warning clickable" :class="{ chosen: alertFilter === 'warning' }"
             @click="toggleAlert('warning')">
          <span class="sum-dot dot-warn"></span>
          <span class="sum-val">{{ warningCount }}</span>
          <span class="sum-lbl">警告</span>
        </div>
        <div class="sum-block sum-block--normal clickable" :class="{ chosen: alertFilter === 'normal' }"
             @click="toggleAlert('normal')">
          <span class="sum-dot dot-ok"></span>
          <span class="sum-val">{{ normalCount }}</span>
          <span class="sum-lbl">正常</span>
        </div>
      </div>

      <!-- 科室 -->
      <nav class="dept-nav" v-if="showDeptNav">
        <button v-for="d in deptTabs" :key="d.dept"
                :class="['dept-pill', { active: curDept === d.dept }]"
                @click="selectDept(d.dept)">
          {{ d.label }}
          <i>{{ d.count }}</i>
        </button>
      </nav>

      <!-- 标签快筛 -->
      <div class="tag-chips" v-if="tagStats.length || rescueRiskCount">
        <span
          :class="['chip', 'chip--rescue', { chosen: rescueOnly }]"
          @click="rescueOnly = !rescueOnly"
        >
          <i class="chip-symbol chip-symbol--rescue">急</i>
          抢救期风险
          <b>{{ rescueRiskCount }}</b>
        </span>
        <span v-for="ts in tagStats" :key="ts.tag"
              :class="['chip', { chosen: tagFilter === ts.tag }]"
              :style="tagFilter === ts.tag ? { background: ts.color + '33', color: ts.color } : {}"
              @click="tagFilter = tagFilter === ts.tag ? '' : ts.tag">
          <i class="chip-symbol" :style="{ background: ts.color || 'var(--color-primary)' }">{{ tagSymbol(ts) }}</i>
          {{ ts.label }}
          <b>{{ ts.count }}</b>
        </span>
      </div>

      <div v-if="forecastStatus.available || forecastStatus.reason" class="forecast-strip">
        <span>轨迹预测</span>
        <strong>{{ forecastStatus.available ? '时序预测已接入' : '模型未就绪' }}</strong>
        <em>{{ forecastStatus.detail }}</em>
        <small v-if="forecastStatus.available">预测概率，非诊断</small>
      </div>

      <div v-if="activeOverviewFilters.length" class="filter-summary">
        <span class="filter-summary__label">当前筛选</span>
        <span v-for="item in activeOverviewFilters" :key="item.key" class="filter-summary__chip">
          {{ item.label }}
        </span>
        <button type="button" class="filter-summary__clear" @click="clearOverviewFilters">
          清空筛选
        </button>
      </div>
    </header>

    <PriorityFocusPanel
      v-if="!loading && priorityRows.length"
      :rows="priorityRows"
      @select="goDetail"
    />

    <section v-if="!loading" class="quick-filter-panel">
      <button
        v-for="item in quickFilters"
        :key="item.key"
        type="button"
        :class="['quick-filter-btn', { active: workflowFilter === item.key }]"
        @click="workflowFilter = workflowFilter === item.key ? 'all' : item.key"
      >
        {{ item.label }}
      </button>
      <span class="filter-sep"></span>
      <select v-model="domainFilter" class="quick-filter-select">
        <option value="">全部领域</option>
        <option value="physiologic_alarm">生理危急</option>
        <option value="clinical_risk">临床风险</option>
        <option value="workflow_reminder">流程提醒</option>
        <option value="quality_gap">质控缺项</option>
        <option value="data_quality">数据质量</option>
        <option value="ai_advisory">AI建议</option>
      </select>
      <select v-model="priorityFilter" class="quick-filter-select">
        <option value="">全部优先级</option>
        <option value="p0">P0·立即</option>
        <option value="p1">P1·尽快</option>
        <option value="p2">P2·本班</option>
        <option value="p3">P3·例行</option>
      </select>
    </section>

    <!-- ====== 加载态 ====== -->
    <LoadingState v-if="loading" message="正在加载患者数据…" />

    <!-- ====== 风险分区 ====== -->
    <section v-else-if="severitySections.length" class="lane-stack">
      <article
        v-for="lane in severitySections"
        :key="lane.key"
        :class="['lane-panel', `lane-panel--${lane.tone}`]"
      >
        <div class="lane-head">
          <div class="lane-copy">
            <div class="lane-title">{{ lane.title }}</div>
            <div class="lane-meta">{{ lane.meta }}</div>
            <div v-if="lane.stats?.length" class="lane-stat-row">
              <span v-for="(item, idx) in lane.stats" :key="`${lane.key}-stat-${idx}`" class="lane-stat-chip">
                {{ item }}
              </span>
            </div>
          </div>
          <div :class="['lane-count', `lane-count--${lane.tone}`]">
            {{ lane.rows.length }} 床
          </div>
        </div>
        <div class="lane-grid">
          <div
            v-for="p in lane.rows"
            :key="p._id"
            class="lane-card-shell"
          >
            <PatientOverviewCard
              :patient="p"
              :initial-bedcard="bedcardDataMap[p._id] || null"
              @select="goDetail"
            />
          </div>
        </div>
      </article>
    </section>

    <EmptyState v-else description="当前筛选下暂无患者" />
  </div>
</template>

<script setup lang="ts">
import { useAuthStore } from '../stores/auth'
import { ref, computed, defineAsyncComponent, watch, onMounted, onUnmounted } from 'vue'
import { LoadingState, EmptyState } from '../components/common/design-system'
import { useRoute, useRouter } from 'vue-router'
import { getDepartments, getPatients, getPatientBundleStatuses, getPatientVitalsForecast, getRecentAlerts, getPatientPriority, getRuntimeConfig, getBatchVitals, getPatientBedcardBatch } from '../api'
import { onAlertMessage } from '../services/alertSocket'
import { buildOrganStateMapByPatient } from '../utils/bodyMap'

const OVERVIEW_CACHE_TTL_MS = 60 * 1000

const auth = useAuthStore()
const overviewCache = new Map<string, {
  ts: number
  patients: any[]
  depts: any[]
  curDept: string
}>()

const PatientOverviewCard = defineAsyncComponent(() => import('../components/overview/PatientOverviewCard.vue'))
const PriorityFocusPanel = defineAsyncComponent(() => import('../components/overview/PriorityFocusPanel.vue'))

const router = useRouter()
const route = useRoute()
const loading = ref(true)
const refreshing = ref(false)
const patients = ref<any[]>([])
const depts = ref<any[]>([])
const curDept = ref('全部')
const tagFilter = ref('')
const alertFilter = ref('')
const rescueOnly = ref(false)
const workflowFilter = ref('all')
// ── V2 分类筛选 ──
const domainFilter = ref('')
const priorityFilter = ref('')
const priorityRows = ref<any[]>([])
const forecastStatus = ref({ available: false, reason: '', detail: '等待患者预测数据' })
const trajectoryConfig = ref<any>({ default_codes: ['HR', 'MAP', 'SBP', 'DBP', 'SpO2', 'RR', 'Temp', 'EtCO2'], horizon_hours: 6 })
let iv: any = null
let offAlert: any = null
let bundleRequestToken = 0

let signalRequestToken = 0
const bedcardDataMap = ref<Record<string, any>>({})

const routeDeptCode = computed(() => {
  const raw = route.query.dept_code || route.query.deptCode || auth.deptCode
  if (Array.isArray(raw)) return raw[0]?.trim() ?? ''
  if (typeof raw === 'string') return raw.trim()
  return ''
})
const routeDeptName = computed(() => {
  const raw = route.query.dept || auth.dept
  if (Array.isArray(raw)) return raw[0]?.trim() ?? ''
  if (typeof raw === 'string') return raw.trim()
  return ''
})
const routeAlertLevel = computed(() => {
  const raw = route.query.alert_level || route.query.alertLevel
  if (Array.isArray(raw)) return raw[0]?.trim() ?? ''
  if (typeof raw === 'string') return raw.trim()
  return ''
})
const routeTag = computed(() => {
  const raw = route.query.tag
  if (Array.isArray(raw)) return raw[0]?.trim() ?? ''
  if (typeof raw === 'string') return raw.trim()
  return ''
})
const routeRescueOnly = computed(() => {
  const raw = route.query.rescue_only || route.query.rescueOnly
  const value = Array.isArray(raw) ? raw[0] : raw
  return String(value || '').toLowerCase() === '1' || String(value || '').toLowerCase() === 'true'
})
const showDeptNav = computed(() => !routeDeptCode.value && !routeDeptName.value)
const overviewCacheKey = computed(() => JSON.stringify({
  dept_code: routeDeptCode.value || '',
  dept: routeDeptName.value || '',
}))

/* ── 科室标签 ── */
const deptTabs = computed(() => {
  const r: Array<{ dept: string; label: string; count: number }> = []
  if (showDeptNav.value) {
    r.push({ dept: '全部', label: '全部', count: patients.value.length })
  }
  depts.value.forEach(d => r.push({
    dept: d.dept,
    label: d.dept.replace('病区', ''),
    count: d.patientCount,
  }))
  return r
})

/* ── 按科室 ── */
const byDept = computed(() =>
  curDept.value === '全部'
    ? patients.value
    : patients.value.filter(p => p.dept === curDept.value)
)

const filteredPatients = computed(() => showList.value)

const quickFilters = [
  { key: 'all', label: '全部' },
  { key: 'critical', label: '危重' },
  { key: 'unhandled', label: '未处理预警' },
  { key: 'new', label: '新发预警' },
  { key: 'up', label: '风险上升' },
  { key: 'vent', label: '机械通气' },
  { key: 'infection', label: '感染风险' },
  { key: 'weaning', label: '脱机候选' },
  { key: 'nutrition', label: '营养风险' },
  { key: 'missing', label: '数据缺失' },
]

const priorityByPatient = computed(() => {
  const map = new Map<string, any>()
  priorityRows.value.forEach((item: any) => map.set(String(item.patient_id || ''), item))
  return map
})

/* ── 标签统计 ── */
const tagStats = computed(() => {
  const m: Record<string, any> = {}
  byDept.value.forEach(p =>
    (p.clinicalTags || []).forEach((t: any) => {
      if (!m[t.tag]) m[t.tag] = { ...t, count: 0 }
      m[t.tag].count++
    })
  )
  return Object.values(m).sort((a: any, b: any) => b.count - a.count)
})

function tagSymbol(item: any) {
  const key = String(item?.tag || '').toLowerCase()
  const map: Record<string, string> = {
    ventilator: '呼',
    crrt: '滤',
    pressure_ulcer: '压',
    infection: '感',
    bleeding: '血',
    consciousness: '神',
    special_care: '护',
    mods: '衰',
  }
  return map[key] || String(item?.label || '?').trim().slice(0, 1) || '?'
}

const rescueRiskCount = computed(() => byDept.value.filter(p => p.hasRescueRisk).length)
const activeOverviewFilters = computed(() => {
  const items: Array<{ key: string; label: string }> = []
  if (alertFilter.value === 'critical') items.push({ key: 'alert', label: '危重患者' })
  else if (alertFilter.value === 'warning') items.push({ key: 'alert', label: '警告 / 高危患者' })
  else if (alertFilter.value === 'normal') items.push({ key: 'alert', label: '正常患者' })
  if (tagFilter.value) {
    const hit = tagStats.value.find((t: any) => t.tag === tagFilter.value)
    items.push({ key: 'tag', label: hit?.label ? `标签 ${hit.label}` : `标签 ${tagFilter.value}` })
  }
  if (rescueOnly.value) items.push({ key: 'rescue', label: '抢救期风险' })
  if (workflowFilter.value && workflowFilter.value !== 'all') {
    const hit = quickFilters.find(item => item.key === workflowFilter.value)
    items.push({ key: 'workflow', label: hit?.label || workflowFilter.value })
  }
  return items
})

/* ── 最终列表 ── */
const showList = computed(() => {
  let ls = byDept.value
  if (rescueOnly.value) ls = ls.filter(p => p.hasRescueRisk)
  if (tagFilter.value) ls = ls.filter(p => (p.clinicalTags || []).some((t: any) => t.tag === tagFilter.value))
  if (alertFilter.value) {
    if (alertFilter.value === 'warning') {
      ls = ls.filter(p => ['warning', 'high'].includes(p.alertLevel))
    } else {
      ls = ls.filter(p => p.alertLevel === alertFilter.value)
    }
  }
  if (workflowFilter.value && workflowFilter.value !== 'all') {
    ls = ls.filter((p: any) => {
      const row = priorityByPatient.value.get(String(p?._id || '')) || {}
      if (workflowFilter.value === 'critical') return row.risk_level === 'critical' || p.alertLevel === 'critical'
      if (workflowFilter.value === 'unhandled') return Number(row.unhandled_alerts || 0) > 0
      if (workflowFilter.value === 'new') return Number(row.new_alerts_6h || 0) > 0
      if (workflowFilter.value === 'up') return row.risk_trend === 'up'
      if (workflowFilter.value === 'vent') return !!row.mechanical_ventilation
      if (workflowFilter.value === 'infection') return !!row.infection_risk
      if (workflowFilter.value === 'weaning') return !!row.weaning_candidate
      if (workflowFilter.value === 'nutrition') return !!row.nutrition_risk
      if (workflowFilter.value === 'missing') return !!row.data_missing
      return true
    })
  }
  return ls
})

const severitySections = computed(() => {
  const rows = showList.value
  const criticalRows = rows.filter((p: any) => p.alertLevel === 'critical')
  const warningRows = rows.filter((p: any) => ['warning', 'high'].includes(String(p.alertLevel || '')))
  const normalRows = rows.filter((p: any) => String(p.alertLevel || '') === 'normal')
  const pendingRows = rows.filter((p: any) => !p.alertLevel || String(p.alertLevel) === 'none')
  const focusRows = (items: any[]) => items
    .slice(0, 3)
    .map((row: any) => ({
      patient_id: String(row?._id || ''),
      bed: String(row?.hisBed || '').trim(),
      name: String(row?.name || '').trim(),
    }))
  return [
    {
      key: 'critical',
      tone: 'critical',
      title: '危急',
      meta: rescueOnly.value ? '抢救期高危床位' : '需立即干预',
      stats: [
        `抢救期 ${criticalRows.filter((row: any) => row?.hasRescueRisk).length}`,
      ],
      featuredRows: focusRows(criticalRows),
      rows: criticalRows,
    },
    {
      key: 'warning',
      tone: 'warning',
      title: '预警',
      meta: '需尽快复评',
      stats: [
        `待复评 ${warningRows.length}`,
      ],
      featuredRows: focusRows(warningRows),
      rows: warningRows,
    },
    {
      key: 'normal',
      tone: 'normal',
      title: '稳定',
      meta: '基础监护',
      stats: [
        `${normalRows.length} 床`,
      ],
      featuredRows: focusRows(normalRows),
      rows: normalRows,
    },
    {
      key: 'pending',
      tone: 'normal',
      title: '待评估',
      meta: '数据不足，需人工确认',
      stats: [`${pendingRows.length} 床`],
      featuredRows: focusRows(pendingRows),
      rows: pendingRows,
    },
  ].filter((section) => section.rows.length > 0)
})

/* ── 统计（不含 alert 筛选，反映其他筛选条件下的各级别数量） ── */
const filteredByOther = computed(() => {
  let ls = byDept.value
  if (rescueOnly.value) ls = ls.filter(p => p.hasRescueRisk)
  if (tagFilter.value) ls = ls.filter(p => (p.clinicalTags || []).some((t: any) => t.tag === tagFilter.value))
  return ls
})
const criticalCount = computed(() => filteredByOther.value.filter(p => p.alertLevel === 'critical').length)
const warningCount = computed(() => filteredByOther.value.filter(p => ['warning', 'high'].includes(p.alertLevel)).length)
const normalCount = computed(() =>
  filteredByOther.value.filter(p => p.alertLevel === 'normal').length
)


/* ── toggle ── */
function toggleAlert(a: string) { alertFilter.value = alertFilter.value === a ? '' : a }

function syncOverviewQuery() {
  const nextQuery: Record<string, any> = { ...route.query }
  if (alertFilter.value) nextQuery.alert_level = alertFilter.value
  else delete nextQuery.alert_level
  if (tagFilter.value) nextQuery.tag = tagFilter.value
  else delete nextQuery.tag
  if (rescueOnly.value) nextQuery.rescue_only = '1'
  else delete nextQuery.rescue_only
  router.replace({ query: nextQuery })
}

function syncDeptQuery(dept: string) {
  const nextQuery: Record<string, any> = { ...route.query }
  if (!dept || dept === '全部') {
    delete nextQuery.dept_code
    delete nextQuery.dept
  } else {
    const hit = depts.value.find((d: any) => d.dept === dept)
    if (hit?.deptCode) {
      nextQuery.dept_code = hit.deptCode
      delete nextQuery.dept
    } else {
      nextQuery.dept = dept
      delete nextQuery.dept_code
    }
  }
  router.replace({ query: nextQuery })
}

function selectDept(dept: string) {
  curDept.value = dept
  alertFilter.value = ''
  tagFilter.value = ''
  rescueOnly.value = false
  workflowFilter.value = 'all'
  if (showDeptNav.value) syncDeptQuery(dept)
}

function goDetail(id: string) {
  const query: Record<string, any> = { ...route.query }
  if (String(query.next || '') === 'documents') {
    query.tab = 'documents'
    delete query.next
  }
  router.push({ path: `/patient/${id}`, query })
}

function clearOverviewFilters() {
  tagFilter.value = ''
  alertFilter.value = ''
  rescueOnly.value = false
  workflowFilter.value = 'all'
  router.replace({
    query: {
      ...(routeDeptCode.value ? { dept_code: routeDeptCode.value } : {}),
      ...(!routeDeptCode.value && routeDeptName.value ? { dept: routeDeptName.value } : {}),
    },
  })
}

/* ── 阈值 ── */
function vc(k: string, v: any): string {
  if (v == null || v === '') return ''
  const n = Number(v)
  if (isNaN(n)) return ''
  const T: Record<string, [number, number, number, number]> = {
    hr: [40, 50, 110, 130], spo2: [85, 92, 999, 999],
    sys: [70, 85, 160, 200], temp: [34, 35.5, 38.5, 40],
    map: [50, 65, 110, 130],
    rr: [6, 10, 25, 35],
  }
  const t = T[k]; if (!t) return ''
  const [critLow, warnLow, warnHigh, critHigh] = t
  if (n < critLow || n > critHigh) return 'crit'
  if (n < warnLow || n > warnHigh) return 'warn'
  return 'ok'
}

// 容错取值：把所有别名都兜进来
function pickV(v: any, ...keys: string[]): any {
  for (const k of keys) {
    if (v[k] !== null && v[k] !== undefined && v[k] !== '') return v[k]
  }
  return undefined
}

function calcLevel(v: any): string {
  if (!v || typeof v !== 'object') return 'none'

  const hr   = pickV(v, 'hr')
  const spo2 = pickV(v, 'spo2')
  const sys  = pickV(v, 'sbp', 'nibp_sys', 'ibp_sys', 'sys')
  const map  = pickV(v, 'map', 'nibp_map', 'ibp_map')
  const temp = pickV(v, 'temp', 't')
  const rr   = pickV(v, 'rr')

  // 有足够结构化监护数据即可做基础分区；待评估只表示数据确实不足。
  const observedVitals = [hr, spo2, sys, map, temp, rr].filter(hasVitalValue)
  if (observedVitals.length < 2) return 'none'

  const cs = [
    vc('hr', hr),
    vc('spo2', spo2),
    vc('sys', sys),
    vc('map', map),
    vc('temp', temp),
    vc('rr', rr),
  ]
  if (cs.includes('crit')) return 'critical'
  if (cs.includes('warn')) return 'warning'

  return 'normal'
}

function hasVitalValue(value: any): boolean {
  return value !== null && value !== undefined && value !== ''
}



function mergeVitals(base: any, preferred: any) {
  const merged: Record<string, any> = {}
  for (const source of [base, preferred]) {
    if (!source || typeof source !== 'object') continue
    for (const [key, value] of Object.entries(source)) {
      if (hasVitalValue(value)) merged[key] = value
    }
  }
  return merged
}

function severityPriority(level: string) {
  const p: Record<string, number> = { none: 0, normal: 1, warning: 2, high: 3, critical: 4 }
  return p[level] ?? 0
}

function isRescueRiskAlert(alert: any) {
  const sev = String(alert?.severity || '').toLowerCase()
  if (sev !== 'high' && sev !== 'critical') return false
  const alertType = String(alert?.alert_type || '').toLowerCase()
  const ruleId = String(alert?.rule_id || '').toLowerCase()
  const category = String(alert?.category || '').toLowerCase()
  if (alertType === 'ai_risk' || category === 'ai_analysis') return false
  const rescueKeywords = [
    'shock', 'sepsis', 'septic', 'cardiac_arrest', 'cardiac', 'pea',
    'pe_', 'embol', 'bleed', 'bleeding', 'resp', 'hypoxia', 'hypotension',
    'deterioration', 'multi_organ', 'post_extubation',
  ]
  const haystack = `${alertType} ${ruleId} ${category}`.toLowerCase()
  const extra = alert?.extra && typeof alert.extra === 'object' ? alert.extra : {}
  return rescueKeywords.some((key) => haystack.includes(key))
    || !!extra?.context_snapshot
    || !!extra?.clinical_chain
    || (Array.isArray(extra?.aggregated_groups) && extra.aggregated_groups.length > 0)
}

function mergeAlertLevel(p: any, computed: string) {
  const holdUntil = p.alertHoldUntil || 0
  if (holdUntil > Date.now()) {
    if (severityPriority(p.alertLevel || 'none') >= severityPriority(computed)) {
      return p.alertLevel
    }
  }
  return computed
}

function applyAlert(alert: any) {
  const pid = String(alert?.patient_id || '')
  if (!pid) return
  const target = patients.value.find(p => String(p._id) === pid)
  if (!target) return
  const sev = String(alert?.severity || 'warning')
  if (severityPriority(sev) >= severityPriority(target.alertLevel || 'none')) {
    target.alertLevel = sev
  }
  if (isRescueRiskAlert(alert)) {
    target.hasRescueRisk = true
    target.rescueRiskSeverity = sev
  }
  target.alertHoldUntil = Date.now() + 30 * 60 * 1000
  target.alertFlash = true
  window.setTimeout(() => { target.alertFlash = false }, 15000)
}

function chunkItems<T>(items: T[], size: number): T[][] {
  const chunks: T[][] = []
  for (let i = 0; i < items.length; i += size) {
    chunks.push(items.slice(i, i + size))
  }
  return chunks
}

function syncOverviewCacheSnapshot() {
  overviewCache.set(overviewCacheKey.value, {
    ts: Date.now(),
    patients: patients.value.map((p: any) => ({ ...p })),
    depts: depts.value.map((d: any) => ({ ...d })),
    curDept: curDept.value,
  })
}

async function hydrateBedcards(items: any[]) {
  const ids = items.map((item: any) => item?._id).filter(Boolean)
  if (!ids.length) return
  try {
    const res = await getPatientBedcardBatch(ids, 30000)
    const data = res.data?.data || {}
    bedcardDataMap.value = data
    let updated = 0
    for (const p of patients.value) {
      const card = data[String(p?._id || '')]
      const vitals = card?.metrics?.vitals && typeof card.metrics.vitals === 'object' ? card.metrics.vitals : {}
      if (!Object.keys(vitals).length) continue
      const merged = mergeVitals(p.vitals || {}, vitals)
      p.vitals = merged
      p.alertLevel = mergeAlertLevel(p, calcLevel(merged))
      updated++
    }
    if (updated) syncOverviewCacheSnapshot()
  } catch {
    // 静默失败，卡片会自行加载
  }
}


async function hydrateBundleStatuses(items: any[]) {
  const token = ++bundleRequestToken
  const targetItems = items
    .filter((item: any) => item && item._id)
    .slice(0, 120)

  for (const item of targetItems) {
    item.bundleStatus = item.bundleStatus || { lights: {} }
  }

  const batches = chunkItems(targetItems, 24)
  const results = await Promise.allSettled(
    batches.map((batch: any[]) => getPatientBundleStatuses(batch.map((item: any) => item._id)))
  )
  if (token !== bundleRequestToken) return
  for (let i = 0; i < batches.length; i++) {
    const r = results[i]!
    const batch = batches[i]!
    if (r.status !== 'fulfilled') {
      for (const item of batch) {
        item.bundleStatus = item.bundleStatus || { lights: {} }
      }
      continue
    }
    const statuses = (r as PromiseFulfilledResult<any>).value?.data?.statuses || {}
    for (const item of batch) {
      item.bundleStatus = statuses[String(item._id)] || item.bundleStatus || { lights: {} }
    }
  }
  syncOverviewCacheSnapshot()
}

async function hydrateForecastPreview(items: any[]) {
  const first = items.find((item: any) => item?._id)
  if (!first) {
    forecastStatus.value = { available: false, reason: '', detail: '暂无患者可预测' }
    return
  }
  try {
    // Use cached config or defaults immediately — don't wait for runtime-config
    const codes = Array.isArray(trajectoryConfig.value?.default_codes) && trajectoryConfig.value.default_codes.length ? trajectoryConfig.value.default_codes.join(',') : 'HR,MAP,SBP,DBP,SpO2,RR,Temp,EtCO2'
    const horizon = Number(trajectoryConfig.value?.horizon_hours || 6)
    // Fire runtime-config in background to update cache for next load
    getRuntimeConfig().then(cfgRes => {
      trajectoryConfig.value = cfgRes.data?.trajectory_forecast || trajectoryConfig.value
    }).catch(() => {})
    const res = await getPatientVitalsForecast(String(first._id), { codes, horizon_hours: horizon }, undefined, 15000)
    const data = res.data || {}
    const topRisk = Array.isArray(data.threshold_risks) && data.threshold_risks.length ? data.threshold_risks[0] : null
    const riskText = topRisk ? ` · 最高风险 ${topRisk.code}${topRisk.operator}${topRisk.threshold} ${Math.round(Number(topRisk.probability || 0) * 100)}%` : ''
    forecastStatus.value = {
      available: !!data.available,
      reason: String(data.reason || ''),
      detail: data.available ? `${data.codes?.join('/') || 'HR/MAP'} 未来 ${data.horizon_hours || horizon}h预测${riskText}` : String(data.reason || '缺少本地 Torch 权重'),
    }
  } catch (error: any) {
    forecastStatus.value = { available: false, reason: error?.message || '接口暂不可用', detail: error?.message || '接口暂不可用' }
  }
}

async function hydrateOverviewSignals(items: any[], params: any) {
  const token = ++signalRequestToken
  refreshing.value = true
  try {
    const [recentAlertRes, priorityRes] = await Promise.all([
      getRecentAlerts(200, params).catch(() => ({ data: { records: [] } })),
      getPatientPriority({ ...params, limit: 160 }).catch(() => ({ data: { data: [] } })),
    ])
    if (token !== signalRequestToken) return
    const recentAlerts = recentAlertRes.data?.records || []
    console.log('[signals] recentAlerts:', recentAlerts.length, 'types:', [...new Set(recentAlerts.map((a: any) => a.alert_type))].slice(0, 10))
    priorityRows.value = Array.isArray(priorityRes.data?.data) ? priorityRes.data.data : []
    const organMapByPatient = buildOrganStateMapByPatient(recentAlerts)
    console.log('[signals] organMapByPatient size:', organMapByPatient.size, 'sample:', organMapByPatient.size > 0 ? Object.fromEntries(organMapByPatient as any) : 'none')
    const rescueSeverityMap = new Map<string, string>()
    const rescuePidSet = new Set(
      recentAlerts
        .filter((alert: any) => isRescueRiskAlert(alert))
        .map((alert: any) => {
          const pid = String(alert?.patient_id || '')
          const sev = String(alert?.severity || 'warning').toLowerCase()
          if (pid && severityPriority(sev) > severityPriority(rescueSeverityMap.get(pid) || 'none')) {
            rescueSeverityMap.set(pid, sev)
          }
          return pid
        })
        .filter(Boolean)
    )

    for (const item of items) {
      const pid = String(item?._id || '')
      const rescueSeverity = rescueSeverityMap.get(pid) || 'none'
      if (severityPriority(rescueSeverity) > severityPriority(item.alertLevel || 'none')) {
        item.alertLevel = rescueSeverity
      }
      item.hasRescueRisk = rescuePidSet.has(pid)
      item.rescueRiskSeverity = rescueSeverity
      item.organMap = organMapByPatient.get(pid) || undefined
      item.workflowPriority = priorityByPatient.value.get(pid) || null
    }

    const ord: Record<string, number> = { critical: 0, high: 1, warning: 2, none: 3, normal: 4 }
    patients.value = [...items].sort((a, b) => {
      const pa = Number(priorityByPatient.value.get(String(a?._id || ''))?.priority_score || 0)
      const pb = Number(priorityByPatient.value.get(String(b?._id || ''))?.priority_score || 0)
      const d0 = pb - pa
      if (d0) return d0
      const d = (ord[a.alertLevel] ?? 9) - (ord[b.alertLevel] ?? 9)
      return d || String(a.hisBed).localeCompare(String(b.hisBed), undefined, { numeric: true })
    })
    syncOverviewCacheSnapshot()
  } finally {
    if (token === signalRequestToken) refreshing.value = false
  }
}

/* ── fmt ── */
/* ── 数据加载 ── */
async function load(options?: { silent?: boolean }) {
  const silent = !!options?.silent
  const cacheKey = overviewCacheKey.value
  const cached = overviewCache.get(cacheKey)
  const cacheFresh = !!cached && (Date.now() - cached.ts < OVERVIEW_CACHE_TTL_MS)
  if (!silent && cacheFresh) {
    patients.value = cached!.patients.map((p: any) => ({ ...p }))
    depts.value = cached!.depts.map((d: any) => ({ ...d }))
    curDept.value = cached!.curDept
    loading.value = false
    refreshing.value = true
  } else if (silent) {
    refreshing.value = true
  } else {
    loading.value = true
  }
  try {
    const deptCode = routeDeptCode.value || String(auth.deptCode || '').trim()
    const deptName = routeDeptName.value || String(auth.dept || '').trim()
    const baseParams: Record<string, any> = deptCode
      ? { dept_code: deptCode, patient_scope: 'in_dept' as const }
      : deptName
        ? { dept: deptName, patient_scope: 'in_dept' as const }
        : { patient_scope: 'in_dept' as const }
    if (domainFilter.value) baseParams.alert_domain = domainFilter.value
    if (priorityFilter.value) baseParams.priority = priorityFilter.value

    let params = { ...baseParams }
    const [dr, pr] = await Promise.all([
      deptCode ? Promise.resolve({ data: { departments: [] } }) : getDepartments(),
      getPatients(params),
    ])
    const allDepts = dr.data.departments || []
    let ls = pr.data.patients || []

    // 安全：账号/会话已绑定科室时，禁止去掉科室条件回退，
    // 避免本科室无数据时看到其他科室患者。
    const accountDeptCode = String(auth.deptCode || '').trim()
    const accountDeptName = String(auth.dept || '').trim()
    const lockedDept = !!(deptCode || deptName || accountDeptCode || accountDeptName)
    if (!ls.length && (deptCode || deptName) && !lockedDept) {
      const fallbackParams = { ...baseParams }
      delete fallbackParams.dept_code
      delete fallbackParams.dept
      try {
        const fallbackRes = await getPatients(fallbackParams)
        ls = fallbackRes.data?.patients || []
        if (ls.length) {
          params = fallbackParams
        }
      } catch { /* 静默失败 */ }
    } else if (!ls.length && lockedDept && !deptCode && !deptName && (accountDeptCode || accountDeptName)) {
      // 路由未带科室但账号有科室：按账号科室再查一次（不跨科）
      const acctParams: Record<string, any> = { patient_scope: 'in_dept' as const }
      if (accountDeptCode) acctParams.dept_code = accountDeptCode
      else if (accountDeptName) acctParams.dept = accountDeptName
      try {
        const acctRes = await getPatients(acctParams)
        ls = acctRes.data?.patients || []
        if (ls.length) params = acctParams
      } catch { /* 静默失败 */ }
    }
    // 批量生命体征异步加载，不阻塞页面渲染
    const bvPromise = getBatchVitals(params).catch(() => ({ data: { vitals: {} } }))

    if (deptCode) {
      const deptNameFromPatients = String(ls.find((item: any) => item?.dept || item?.hisDept)?.dept || ls.find((item: any) => item?.dept || item?.hisDept)?.hisDept || '').trim()
      depts.value = deptNameFromPatients
        ? [{ dept: deptNameFromPatients, deptCode, patientCount: ls.length }]
        : []
      curDept.value = deptNameFromPatients || '全部'
    } else if (deptName) {
      depts.value = allDepts.filter((d: any) => d.dept === deptName)
      if (depts.value.length) curDept.value = deptName
      else if (ls.length) curDept.value = ls[0].dept
      else curDept.value = '全部'
    } else {
      depts.value = allDepts
      if (!depts.value.some((d: any) => d.dept === curDept.value)) {
        curDept.value = '全部'
      }
    }

    const all = ls.map((p: any) => {
      const mergedVitals = mergeVitals(p.vitals || p.latestVitals || {}, {})
      return {
        ...p,
        vitals: mergedVitals,
        alertLevel: mergeAlertLevel(p, calcLevel(mergedVitals)),
        hasRescueRisk: false,
        rescueRiskSeverity: 'none',
        organMap: undefined,
        workflowPriority: null,
        bundleStatus: p.bundleStatus || { lights: {} },
      }
    })
    patients.value = all
    loading.value = false
    syncOverviewCacheSnapshot()
    void hydrateOverviewSignals(all, params)
    void hydrateBundleStatuses(all)
    void hydrateForecastPreview(all)
    void hydrateBedcards(all)
    // 等待批量生命体征返回后更新患者数据
    bvPromise.then((bvRes: any) => {
      const bvData = bvRes?.data?.vitals || {}
      const bvKeys = Object.keys(bvData)
      console.log('[vitals-batch] response keys:', bvKeys.length, 'sample:', bvKeys.slice(0, 3).map(k => ({ id: k, vitals: bvData[k] })))
      if (!bvKeys.length) return
      let updated = 0
      for (const p of patients.value) {
        const bv = bvData[p._id] || {}
        if (!Object.keys(bv).length) continue
        const merged = mergeVitals(p.vitals || {}, bv)
        p.vitals = merged
        const level = calcLevel(merged)
        p.alertLevel = mergeAlertLevel(p, level)
        if (updated < 3) console.log('[vitals-batch] patient', p._id, 'merged keys:', Object.keys(merged), 'level:', level, 'merged sample:', { hr: merged.hr, spo2: merged.spo2, sbp: merged.sbp, rr: merged.rr, temp: merged.temp })
        updated++
      }
      console.log('[vitals-batch] updated', updated, '/', patients.value.length, 'patients')
      syncOverviewCacheSnapshot()
    }).catch((err: any) => { console.warn('[vitals-batch] failed:', err) })
  } catch (e) { console.error(e) }
  finally {
    refreshing.value = false
    loading.value = false
  }
}

watch(
  () => [routeDeptCode.value, routeDeptName.value],
  () => {
    tagFilter.value = routeTag.value
    alertFilter.value = routeAlertLevel.value
    rescueOnly.value = routeRescueOnly.value
    load()
  },
  { immediate: true }
)

// 服务端筛选：重新加载
watch([domainFilter, priorityFilter], () => {
  syncOverviewQuery()
  load({ silent: false })
})

// 客户端筛选：只同步 URL，不重新加载
watch([alertFilter, tagFilter, rescueOnly], () => {
  syncOverviewQuery()
})

onMounted(() => { iv = setInterval(() => load({ silent: true }), 60000) })
onMounted(() => {
  offAlert = onAlertMessage(msg => {
    if (msg?.type === 'alert') applyAlert(msg.data)
  })
})
onUnmounted(() => {
  clearInterval(iv)
  if (offAlert) offAlert()
})
</script>

<style scoped>
.overview {
  position: relative;
  background: var(--bg-base);
  padding: 24px;
  min-height: 100%;
  color: var(--text-main);
  font-family: 'Noto Sans SC', 'Microsoft YaHei', 'PingFang SC', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
}
.top-bar {
  margin-bottom: 24px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface);
  border-radius: var(--radius-lg, 8px);
}
.summary-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.sum-block {
  display: flex;
  font-variant-numeric: tabular-nums;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border);
  transition: all 0.2s;
}
.sum-block.clickable { cursor: pointer; }
.sum-block.clickable:hover {
  border-color: var(--color-primary);
  font-variant-numeric: tabular-nums;
}
.sum-block.chosen {
  background: var(--color-primary-bg);
  font-variant-numeric: tabular-nums;
  border-color: var(--color-primary);
}
.sum-val {
  font-family: 'Rajdhani', sans-serif;
  font-variant-numeric: tabular-nums;
  font-size: var(--text-metric-normal);
  font-weight: 700;
  color: var(--text-main);
}
.sum-lbl {
  font-size: var(--text-label);
  font-variant-numeric: tabular-nums;
  color: var(--color-text-secondary);
  font-weight: 500;
}
.sum-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
.dot-crit { background: var(--color-danger); }
.dot-warn { background: var(--color-warning); }
.dot-ok { background: var(--color-success); }
.sum-divider { width: 1px; height: 24px; background: var(--color-border); margin: 0 4px; }
.sum-sync {
  display: inline-flex;
  font-variant-numeric: tabular-nums;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding: 0 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface-secondary);
  color: var(--color-text-secondary);
  font-size: var(--text-label);
}
.sum-sync-dot {
  width: 6px;
  font-variant-numeric: tabular-nums;
  height: 6px;
  border-radius: 50%;
  background: var(--color-success);
  animation: blink 1.1s infinite;
}
@keyframes blink { 0%,100%{opacity:1} 50%{opacity:.3} }

.dept-nav { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 2px; }
.dept-pill {
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  padding: 6px 12px;
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.2s;
  font-weight: 500;
}
.dept-pill i { font-style: normal; font-size: var(--text-label); opacity: 0.7; margin-left: 4px; font-weight: 600; }
.dept-pill:hover {
  color: var(--color-text-primary);
  border-color: var(--color-primary);
}
.dept-pill.active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-text-inverse);
}
.dept-pill.active i { opacity: 0.8; color: rgba(255,255,255,0.8); }

.tag-chips { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--text-label); padding: 4px 10px; border-radius: var(--radius-tag);
  background: var(--color-bg-surface);
  color: var(--color-text-secondary);
  cursor: pointer;
  border: 1px solid var(--color-border);
  transition: all 0.15s;
  white-space: nowrap;
  font-weight: 500;
}
.chip-symbol {
  width: 16px;
  height: 16px;
  border-radius: var(--radius-tag);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--color-text-inverse);
  font-size: var(--text-label);
  font-style: normal;
  font-weight: 700;
  line-height: 1;
}
.chip-symbol--rescue {
  background: var(--color-danger);
}
.chip:hover { border-color: var(--color-primary); }
.chip.chosen {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
  color: var(--color-primary);
}
.chip b { font-weight: 600; margin-left: 2px; }
.chip--rescue {
  color: var(--color-danger);
  border-color: var(--color-critical-border);
}
.chip--rescue:hover {
  border-color: var(--color-danger);
}
.chip--rescue.chosen {
  background: var(--color-danger-bg);
  border-color: var(--color-danger);
}

.filter-summary {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.filter-summary__label {
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  font-weight: 500;
}

.filter-summary__chip {
  display: inline-flex;
  align-items: center;
  min-height: 26px;
  padding: 0 8px;
  border-radius: var(--radius-tag);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface-secondary);
  color: var(--color-text-primary);
  font-size: var(--text-label);
}

.filter-summary__clear {
  min-height: 26px;
  padding: 0 8px;
  border-radius: var(--radius-tag);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface);
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  cursor: pointer;
  transition: all 0.15s ease;
}

.filter-summary__clear:hover {
  color: var(--color-danger);
  border-color: var(--color-danger);
}
.forecast-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: var(--color-bg-surface-secondary);
}
.forecast-strip span {
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  font-weight: 600;
}
.forecast-strip strong {
  color: var(--text-main);
  font-size: var(--text-body);
}
.forecast-strip em {
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  font-style: normal;
}
.forecast-strip small {
  margin-left: auto;
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  white-space: nowrap;
}

.quick-filter-panel {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 12px 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: var(--color-bg-surface);
  margin-bottom: 16px;
}
.quick-filter-btn {
  min-height: 32px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface);
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}
.quick-filter-btn:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}
.quick-filter-btn.active {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: var(--color-text-inverse);
}
.filter-sep { display:inline-block;width:1px;height:20px;background:var(--color-border);margin:0 4px;vertical-align:middle; }
.quick-filter-select {
  display:inline-flex;align-items:center;min-height:32px;padding:0 10px;
  border-radius: var(--radius-md);border:1px solid var(--color-border);
  background:var(--color-bg-surface);color:var(--text-main);font-size: var(--text-label);
  cursor:pointer;outline:none;
}
.quick-filter-select:focus { border-color:var(--color-primary); }

.loader {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 50vh;
  color: var(--color-text-secondary);
  gap: 14px;
}
.loader-ring {
  width: 36px; height: 36px; border: 3px solid var(--color-border);
  border-top-color: var(--color-primary); border-radius: 50%;
  animation: spin .7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg) } }

.lane-stack {
  display: grid;
  gap: 16px;
}
.lane-panel {
  position: relative;
  display: grid;
  gap: 12px;
  padding: 16px;
  border-radius: var(--radius-lg, 8px);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface);
}
.lane-panel::before {
  content: '';
  position: absolute;
  inset: 0 0 auto 0;
  height: 3px;
  border-radius: 8px 8px 0 0;
}
.lane-panel--critical::before { background: var(--color-danger); }
.lane-panel--warning::before { background: var(--color-warning); }
.lane-panel--normal::before { background: var(--color-success); }
.lane-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.lane-copy {
  display: grid;
  gap: 2px;
}
.lane-title {
  color: var(--text-main);
  font-size: var(--text-section-title);
  font-weight: 600;
}
.lane-meta {
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  line-height: 1.5;
}
.lane-stat-row {
  display: flex;
  font-variant-numeric: tabular-nums;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
}
.lane-stat-chip {
  display: inline-flex;
  font-variant-numeric: tabular-nums;
  align-items: center;
  min-height: 20px;
  padding: 0 6px;
  border-radius: var(--radius-tag);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface-secondary);
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  font-weight: 500;
}
.lane-count {
  display: inline-flex;
  font-variant-numeric: tabular-nums;
  align-items: center;
  min-height: 28px;
  padding: 0 10px;
  border-radius: var(--radius-md);
  background: var(--color-bg-surface-secondary);
  border: 1px solid var(--color-border);
  color: var(--text-main);
  font-size: var(--text-body);
  font-weight: 600;
}
.lane-count--critical {
  background: var(--color-danger-bg);
  font-variant-numeric: tabular-nums;
  border-color: var(--color-critical-border);
  color: var(--color-danger);
}
.lane-count--warning {
  background: var(--color-warning-bg);
  font-variant-numeric: tabular-nums;
  border-color: var(--color-high-risk-border);
  color: var(--color-warning);
}
.lane-count--normal {
  background: var(--color-success-bg);
  font-variant-numeric: tabular-nums;
  border-color: var(--color-normal-border);
  color: var(--color-success);
}
.lane-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
.lane-card-shell {
  position: relative;
  width: 100%;
}
.lane-brief {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface-secondary);
}
.lane-brief__label {
  color: var(--color-text-secondary);
  font-size: var(--text-label);
  font-weight: 500;
  flex: 0 0 auto;
}
.lane-brief__text {
  color: var(--text-main);
  font-size: var(--text-body);
  line-height: 1.45;
}
.lane-brief__list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.lane-brief__chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 24px;
  padding: 0 8px;
  border-radius: var(--radius-tag);
  border: 1px solid var(--color-border);
  background: var(--color-bg-surface);
  color: var(--text-main);
  font-size: var(--text-label);
}
.lane-brief__chip strong {
  color: var(--text-main);
  font-size: var(--text-label);
}
.overview-empty {
  min-height: 200px;
  display: grid;
  place-items: center;
  border: 1px dashed var(--color-border);
  border-radius: var(--radius-lg);
  color: var(--color-text-secondary);
  background: var(--color-bg-surface);
  font-size: var(--text-body);
}


.overview {
  padding: 18px;
}
.top-bar {
  border-radius: var(--card-radius);
  clip-path: none;
}
.summary-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(128px, 1fr));
  align-items: stretch;
}
.sum-block {
  min-width: 0;
  font-variant-numeric: tabular-nums;
  justify-content: center;
  clip-path: none;
}
.sum-divider {
  display: none;
  font-variant-numeric: tabular-nums;
}
.dept-nav {
  scrollbar-width: thin;
}
.tag-chips,
.filter-summary {
  align-items: center;
}
.command-strip {
  grid-template-columns: repeat(auto-fit, minmax(156px, 1fr));
}
.lane-stack {
  gap: 14px;
}
.lane-panel {
  gap: 14px;
  padding: 14px;
  border-radius: var(--card-radius);
}
.lane-panel::before {
  border-radius: var(--radius-lg) var(--radius-lg) 0 0;
}
.lane-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
}
.lane-copy {
  min-width: 0;
}
.lane-grid {
  grid-template-columns: repeat(auto-fit, minmax(320px, 360px));
  justify-content: center;
  gap: 14px;
  align-items: stretch;
}
.lane-card-shell {
  min-width: 0;
  width: 100%;
  max-width: 360px;
  justify-self: center;
  display: flex;
}
.lane-card-shell :deep(.card) {
  height: auto;
  min-height: 0;
}
.lane-brief {
  align-items: center;
}

@media (max-width: 900px) {
  .overview {
    padding: 16px;
  }
  .top-bar {
    padding: 12px;
  }
  .command-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .lane-panel {
    padding: 14px;
  }
  .lane-title {
    font-size: var(--text-section-title);
  }
  .lane-grid {
    grid-template-columns: minmax(0, 1fr);
    justify-content: stretch;
  }
  .lane-card-shell {
    max-width: none;
  }
  .command-strip {
    grid-template-columns: 1fr;
  }
  .lane-brief {
    flex-direction: column;
  }
  .lane-head {
    grid-template-columns: 1fr;
  }
  .lane-card-shell :deep(.card) {
    height: auto;
    min-height: 0;
  }
}

/* ── 紧凑布局：单行 KPI、筛选同排、卡片自适应列宽（参照公司 patient_card 病区概览） ── */
.overview { padding: 12px 16px; gap: 10px; background: var(--color-bg-page, #F7F8FA); }
.top-bar { padding: 8px 12px; gap: 8px; border: 1px solid var(--color-border, #E6E5E3); box-shadow: none; background: #fff; }
.summary-row { display: flex; flex-wrap: wrap; align-items: center; gap: 2px; }
.ov-title { margin: 0 12px 0 0; font-size: 16px; font-weight: 700; color: var(--color-text-primary, #2C2C2B); }
.sum-block { flex: none; display: inline-flex; align-items: baseline; gap: 5px; padding: 4px 12px; border: none; border-radius: 6px; background: transparent; box-shadow: none; min-height: 0; border-right: 1px solid var(--color-divider, #EFEEEC); }
.sum-block .sum-val { font-size: 18px; font-weight: 700; }
.sum-block .sum-lbl { font-size: 12px; color: var(--color-text-tertiary, #7D7A75); }
.sum-block.clickable:hover { background: var(--color-primary-bg, #E8F0FE); }
.sum-block.chosen { background: var(--color-primary, #2F6FED); }
.sum-block.chosen .sum-val, .sum-block.chosen .sum-lbl { color: #fff; }
.sum-block--critical .sum-val { color: var(--color-danger, #D95C58); }
.sum-block--warning .sum-val { color: var(--color-warning, #C47B1A); }
.dept-nav, .tag-chips { gap: 4px; }
.forecast-strip { display: none; }
.quick-filter-panel { padding: 6px 10px; gap: 6px; border: 1px solid var(--color-border, #E6E5E3); box-shadow: none; background: #fff; }
.quick-filter-btn { border-radius: 999px; padding: 3px 12px; font-size: 12px; min-height: 0; }
.quick-filter-btn.active { background: var(--color-primary, #2F6FED); border-color: var(--color-primary, #2F6FED); color: #fff; }
.quick-filter-select { height: 26px; font-size: 12px; }
.lane-stack { gap: 12px; }
.lane-panel { padding: 0; gap: 0; border: none; background: transparent; box-shadow: none; }
.lane-panel::before { display: none; }
.lane-head { display: flex; align-items: center; justify-content: flex-start; gap: 10px; padding: 4px 2px 8px; }
.lane-copy { flex: none; }
.top-bar { display: flex; flex-direction: row; flex-wrap: wrap; align-items: center; justify-content: flex-start; }
.top-bar .summary-row { justify-content: flex-start; flex: 1 1 auto; width: auto; }
.top-bar .dept-nav { flex: none; margin-left: auto; padding-bottom: 0; }
.top-bar .tag-chips, .top-bar .filter-summary { flex-basis: 100%; }
.lane-copy { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.lane-title { font-size: 14px; font-weight: 700; }
.lane-panel--critical .lane-title { color: var(--color-danger, #D95C58); }
.lane-panel--warning .lane-title { color: var(--color-warning, #C47B1A); }
.lane-meta { font-size: 12px; color: var(--color-text-tertiary, #7D7A75); }
.lane-count { order: -1; font-size: 12px; padding: 1px 8px; border-radius: 999px; }
.lane-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); justify-content: stretch; gap: 10px; }
.lane-card-shell { max-width: none; justify-self: stretch; border: none; padding: 0; background: none; box-shadow: none; }
</style>


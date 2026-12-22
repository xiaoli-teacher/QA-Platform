<template>
  <div class="dashboard">
    <!-- 欢迎 + 项目选择：默认全部项目（不自动选第一个） -->
    <el-card shadow="never" class="welcome">
      <div class="welcome-row">
        <div>
          <h2>欢迎回来，{{ userStore.displayName }}</h2>
          <p>这里汇总你可访问项目的执行数据：结果分布、项目健康度、响应耗时、通过率趋势与最近批量任务。</p>
        </div>
        <el-select v-model="projectId" placeholder="全部项目（全局）" clearable class="project-filter" @change="loadAll">
          <el-option label="全部项目（全局）" :value="null" />
          <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
        </el-select>
      </div>
    </el-card>

    <section v-if="attentionBatch" class="attention" aria-label="最近需关注批次">
      <div>
        <p>最近需关注批次</p>
        <strong>{{ attentionBatch.name }}</strong>
        <div class="attention-meta">
          <el-tag size="small" :type="statusType(attentionBatch.status)">{{ statusLabel(attentionBatch.status) }}</el-tag>
          <span>{{ attentionBatch.failed }} 失败 · {{ attentionBatch.error }} 异常</span>
        </div>
      </div>
      <el-button type="primary" plain @click="openReport(attentionBatch)">查看报告</el-button>
    </section>

    <!-- 核心指标卡片 -->
    <el-row :gutter="16" class="stats">
      <el-col :xs="12" :sm="12" :lg="6" v-for="c in cards" :key="c.label">
        <el-card shadow="never">
          <div class="stat">
            <div class="label">{{ c.label }}</div>
            <div class="value" :style="{ color: c.color || '#16192b' }">{{ c.value }}</div>
            <div class="note">{{ c.note }}</div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 数据洞察：结果分布 / 项目健康度 / 响应耗时 -->
    <el-row :gutter="16" class="insights">
      <el-col :xs="24" :sm="24" :lg="8">
        <el-card shadow="never" class="insight-card">
          <template #header>执行结果分布</template>
          <div v-if="distTotal" class="dist-bar">
            <div class="seg ok" :style="{ width: pct(dist.success) + '%' }" />
            <div class="seg bad" :style="{ width: pct(dist.failed) + '%' }" />
            <div class="seg warn" :style="{ width: pct(dist.error) + '%' }" />
          </div>
          <div v-else class="muted">暂无执行记录</div>
          <div class="dist-legend">
            <span><i class="ok" />通过 {{ dist.success || 0 }}（{{ pct(dist.success) }}%）</span>
            <span><i class="bad" />失败 {{ dist.failed || 0 }}（{{ pct(dist.failed) }}%）</span>
            <span><i class="warn" />异常 {{ dist.error || 0 }}（{{ pct(dist.error) }}%）</span>
          </div>
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="24" :lg="8">
        <el-card shadow="never" class="insight-card">
          <template #header>项目健康度（通过率）</template>
          <div v-if="health.length" class="health-list">
            <div v-for="h in health" :key="h.project_id" class="health-row">
              <span class="h-name">{{ h.project_name }}</span>
              <div class="h-bar"><div class="h-fill" :style="{ width: h.pass_rate + '%' }" /></div>
              <span class="h-pct">{{ h.pass_rate }}%</span>
            </div>
          </div>
          <el-empty v-else description="暂无项目数据" :image-size="50" />
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="24" :lg="8">
        <el-card shadow="never" class="insight-card">
          <template #header>响应耗时分析</template>
          <div class="dur-grid">
            <div><div class="d-label">平均</div><div class="d-val">{{ duration.avg_ms || 0 }}<small> ms</small></div></div>
            <div><div class="d-label">P95</div><div class="d-val">{{ duration.p95_ms || 0 }}<small> ms</small></div></div>
            <div><div class="d-label">最慢</div><div class="d-val">{{ duration.max_ms || 0 }}<small> ms</small></div></div>
          </div>
          <div class="muted dur-note">
            最慢用例：{{ duration.slowest_case || '-' }} · 样本 {{ duration.sample || 0 }} 条
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <!-- 近 N 天趋势：轻量 SVG 折线图，零图表依赖 -->
      <el-col :xs="24" :sm="24" :lg="16">
        <el-card shadow="never" class="chart-card">
          <template #header>
            <div class="card-head">
              <span>近 {{ days }} 天执行趋势</span>
              <el-radio-group v-model="days" size="small" @change="loadTrend">
                <el-radio-button :value="7">7 天</el-radio-button>
                <el-radio-button :value="14">14 天</el-radio-button>
                <el-radio-button :value="30">30 天</el-radio-button>
              </el-radio-group>
            </div>
          </template>
          <div v-if="hasTrend" class="chart">
            <svg viewBox="0 0 700 220" preserveAspectRatio="none" class="svg-chart">
              <g v-for="i in 5" :key="'g' + i">
                <line x1="40" :y1="20 + (i - 1) * 40" x2="690" :y2="20 + (i - 1) * 40"
                      stroke="#eef0f5" stroke-width="1" />
                <text x="34" :y="24 + (i - 1) * 40" text-anchor="end" font-size="10" fill="#9aa1b2">
                  {{ (5 - i) * 25 }}
                </text>
              </g>
              <polyline :points="linePoints('total')" fill="none" stroke="#4f46e5" stroke-width="2.5" />
              <polyline :points="linePoints('pass_rate')" fill="none" stroke="#2fa35c" stroke-width="2" stroke-dasharray="5 3" />
              <circle v-for="(p, i) in chartPoints('total')" :key="'c' + i" :cx="p[0]" :cy="p[1]" r="3.5" fill="#4f46e5" />
            </svg>
            <div class="chart-axis">
              <span v-for="t in trend" :key="t.date">{{ t.date.slice(5) }}</span>
            </div>
            <div class="legend">
              <span><i style="background:#4f46e5"></i> 执行数</span>
              <span><i style="background:#2fa35c"></i> 通过率(%)</span>
            </div>
          </div>
          <el-empty v-else description="暂无执行数据，去「接口用例」页跑几条用例" :image-size="70" />
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="24" :lg="8">
        <el-card shadow="never" class="worker-card">
          <template #header>异步任务链路</template>
          <div class="worker-state">
            <el-tag :type="workerOk ? 'success' : 'info'" size="large">
              {{ workerOk ? 'Worker 在线' : '未检测' }}
            </el-tag>
          </div>
          <p class="note">批量执行与定时回归依赖 Redis + Worker；单条执行不依赖。</p>
          <el-button v-if="userStore.isAdmin" size="small" :loading="checking" @click="checkWorker">检测 Worker</el-button>
          <el-button v-if="userStore.isAdmin" size="small" :loading="deploymentChecking" @click="checkDeployment">部署检查</el-button>
        </el-card>

        <el-card shadow="never" class="rank-card">
          <template #header>未通过次数排行</template>
          <div v-if="ranking.length">
            <div v-for="(r, i) in ranking" :key="r.case_id || i" class="rank-row">
              <span class="rank-no">{{ i + 1 }}</span>
              <span class="rank-name">{{ r.case_name }}</span>
              <el-tag size="small" type="danger">未通过 {{ r.failed + r.error }} 次</el-tag>
            </div>
          </div>
          <el-empty v-else description="暂无失败用例" :image-size="55" />
        </el-card>
      </el-col>
    </el-row>

    <!-- 最近批量任务 -->
    <el-card shadow="never" class="recent-card">
      <template #header>
        <div class="card-head">
          <span>最近批量任务</span>
          <el-button link type="primary" @click="$router.push('/tasks')">查看全部 →</el-button>
        </div>
      </template>
      <el-table v-if="recent.length" :data="recent" size="small" class="recent-table">
        <el-table-column prop="name" label="任务" min-width="200" show-overflow-tooltip />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="120">
          <template #default="{ row }">{{ row.done }}/{{ row.total }}</template>
        </el-table-column>
        <el-table-column label="通过率" width="90">
          <template #default="{ row }">{{ row.pass_rate }}%</template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="160" />
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openReport(row)">
              报告
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="recent.length" class="recent-mobile">
        <article v-for="row in recent" :key="row.id" class="recent-item">
          <strong>{{ row.name }}</strong>
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
          <span>{{ row.done }}/{{ row.total }} 已执行 · {{ row.pass_rate }}% 通过</span>
          <el-button link type="primary" @click="openReport(row)">查看报告</el-button>
        </article>
      </div>
      <el-empty v-else description="暂无批量任务" :image-size="60" />
    </el-card>
    <el-dialog v-model="deploymentVisible" title="部署检查" width="min(700px, 96vw)">
      <el-table :data="deploymentChecks" size="small">
        <el-table-column prop="name" label="检查项" width="130" />
        <el-table-column label="结果" width="85"><template #default="{ row }">
          <el-tag :type="row.ok ? 'success' : 'warning'">{{ row.ok ? '通过' : '需处理' }}</el-tag>
        </template></el-table-column>
        <el-table-column prop="detail" label="说明" min-width="200" />
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import request from '@/api/request'
import { apiProjects } from '@/api/case'
import { apiCaseRanking, apiInsights, apiOverview, apiRecentBatches, apiTrend } from '@/api/stats'

const userStore = useUserStore()
const router = useRouter()
const projects = ref([])
const projectId = ref(null) // 默认全部项目（全局），不自动选第一个
const deploymentChecking = ref(false)
const deploymentVisible = ref(false)
const deploymentChecks = ref([])

async function checkDeployment() {
  if (deploymentChecking.value) return
  deploymentChecking.value = true
  try {
    const result = await request.get('/ops/deployment-check', { timeout: 30000 })
    deploymentChecks.value = result.checks
    deploymentVisible.value = true
  } catch { /* 请求层已提示 */ }
  finally { deploymentChecking.value = false }
}
const overview = ref({})
const trend = ref([])
const ranking = ref([])
const recent = ref([])
const attentionBatch = ref(null)
const insights = ref({})
const days = ref(7)

const workerOk = ref(false)
const checking = ref(false)
let dashboardRequest = 0
let trendRequest = 0

const cards = computed(() => [
  { label: '接口用例', value: overview.value.total_cases ?? '-', note: '当前范围下的用例总数' },
  { label: '累计执行', value: overview.value.total_runs ?? '-', note: `今日 ${overview.value.today_runs ?? 0} 次` },
  {
    label: '通过率',
    value: `${overview.value.pass_rate ?? 0}%`,
    note: `通过 ${overview.value.success_runs ?? 0} / 失败 ${overview.value.failed_runs ?? 0}`,
    color: '#2fa35c',
  },
  { label: '批量任务', value: overview.value.total_batches ?? '-', note: '手动 + 定时回归' },
])

const statusLabel = (s) => ({ pending: '排队中', running: '执行中', success: '通过', failed: '失败', error: '异常' }[s] || s)
const statusType = (s) => ({ pending: 'info', running: 'primary', success: 'success', failed: 'danger', error: 'warning' }[s] || 'info')

// ---- 数据洞察 ----
const dist = computed(() => insights.value.distribution || {})
const distTotal = computed(() => (dist.value.success || 0) + (dist.value.failed || 0) + (dist.value.error || 0))
const pct = (n) => (distTotal.value ? Math.round(((n || 0) / distTotal.value) * 100) : 0)
const health = computed(() => insights.value.project_health || [])
const duration = computed(() => insights.value.duration || {})

const hasTrend = computed(() => trend.value.some((t) => t.total > 0))

/** 把趋势数据映射成 SVG 坐标（Y 轴：执行数 0~100，通过率 0~100） */
function chartPoints(key) {
  const n = trend.value.length || 1
  return trend.value.map((t, i) => {
    const x = 40 + (i * 650) / Math.max(n - 1, 1)
    const v = key === 'total' ? Math.min(t.total, 100) : t.pass_rate
    const y = 180 - (v / 100) * 160
    return [x, y]
  })
}
const linePoints = (key) => chartPoints(key).map((p) => p.join(',')).join(' ')

async function loadAll() {
  const generation = ++dashboardRequest
  const id = projectId.value
  overview.value = {}
  ranking.value = []
  recent.value = []
  insights.value = {}
  attentionBatch.value = null
  await Promise.allSettled([
    loadTrend(),
    apiOverview(id).then(data => { if (generation === dashboardRequest) overview.value = data }),
    apiCaseRanking(id, 5).then(data => { if (generation === dashboardRequest) ranking.value = data }),
    apiRecentBatches(id, 5).then(data => { if (generation === dashboardRequest) recent.value = data }),
    apiRecentBatches(id, 1, true).then(data => { if (generation === dashboardRequest) attentionBatch.value = data[0] || null }),
    apiInsights(id).then(data => { if (generation === dashboardRequest) insights.value = data }),
  ])
}

async function loadTrend() {
  const generation = ++trendRequest
  trend.value = []
  try {
    const data = await apiTrend(projectId.value, days.value)
    if (generation === trendRequest) trend.value = data
  } catch { /* 请求层已提示 */ }
}

function openReport(batch) {
  router.push({ path: '/reports', query: { run_id: batch.id } })
}

async function checkWorker() {
  checking.value = true
  try {
    const result = await request.post('/ops/celery-ping', {}, { timeout: 15000 })
    workerOk.value = result === 'pong'
    ElMessage.success(workerOk.value ? 'Celery Worker 链路正常' : `Worker 返回异常：${result}`)
  } catch (e) {
    workerOk.value = false
  } finally {
    checking.value = false
  }
}

onMounted(async () => {
  await Promise.allSettled([loadAll(), apiProjects().then(data => { projects.value = data })])
})
</script>

<style scoped>
.dashboard { display: flex; flex-direction: column; gap: 16px; }
.welcome { border-radius: 10px; }
.welcome-row { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px; }
.project-filter { width: min(100%, 220px); }
.attention { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
  background: #fff8eb; border: 1px solid #f0d8ae; border-radius: 10px; padding: 14px 16px; }
.attention p { margin: 0 0 5px; color: #765327; font-size: 13px; }
.attention strong { overflow-wrap: anywhere; }
.attention-meta { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 6px; font-size: 13px; }
.dashboard :deep(.el-row) { row-gap: 12px; }
.recent-mobile { display: none; }
.recent-item { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px;
  padding: 10px 0; border-top: 1px solid #e6e8ef; }
.recent-item strong { overflow-wrap: anywhere; }
.recent-item span { font-size: 12px; }
.welcome h2 { margin: 4px 0 8px; font-size: 18px; font-weight: 650; }
.welcome p { margin: 0; color: #6f7689; font-size: 13px; }
.stats, .insights { margin-bottom: 0; }
.stat .label { color: #6f7689; font-size: 12.5px; }
.stat .value { font-size: 26px; font-weight: 650; margin: 6px 0 4px; }
.stat .note { color: #9aa1b1; font-size: 12px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.chart-card, .recent-card, .insight-card { border-radius: 10px; }
.chart { width: 100%; }
.svg-chart { width: 100%; height: 220px; }
.chart-axis { display: flex; justify-content: space-between; padding: 0 8px 0 40px; font-size: 11px; color: #9aa1b2; }
.legend { display: flex; gap: 16px; justify-content: center; font-size: 12px; color: #6f7689; margin-top: 8px; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; }
.worker-card, .rank-card { border-radius: 10px; margin-bottom: 16px; }
.worker-state { margin-bottom: 10px; }
.note, .muted { color: #9aa1b1; font-size: 12px; line-height: 1.6; }
.rank-row { display: flex; align-items: center; gap: 8px; padding: 7px 0; border-bottom: 1px dashed #f0f1f5; font-size: 13px; }
.rank-no { width: 18px; height: 18px; border-radius: 50%; background: #eef0ff; color: #4f46e5; font-size: 11px; display: grid; place-items: center; }
.rank-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* 数据洞察 */
.insight-card { min-height: 150px; }
.dist-bar { display: flex; height: 14px; border-radius: 7px; overflow: hidden; background: #f0f1f5; margin: 4px 0 12px; }
.dist-bar .seg { height: 100%; }
.dist-bar .ok, .dist-legend i.ok { background: #2fa35c; }
.dist-bar .bad, .dist-legend i.bad { background: #d94f4f; }
.dist-bar .warn, .dist-legend i.warn { background: #e6a23c; }
.dist-legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; color: #6f7689; }
.dist-legend i { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 4px; }
.health-list { max-height: 118px; overflow: auto; }
.health-row { display: flex; align-items: center; gap: 8px; padding: 4px 0; font-size: 12px; }
.h-name { width: 84px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #4a5062; }
.h-bar { flex: 1; height: 8px; background: #f0f1f5; border-radius: 4px; overflow: hidden; }
.h-fill { height: 100%; background: #4f46e5; border-radius: 4px; }
.h-pct { width: 42px; text-align: right; color: #6f7689; font-family: Consolas, monospace; }
.dur-grid { display: flex; justify-content: space-between; gap: 8px; text-align: center; }
.d-label { font-size: 12px; color: #6f7689; }
.d-val { font-size: 22px; font-weight: 650; margin-top: 4px; color: #16192b; }
.d-val small { font-size: 11px; font-weight: 400; color: #9aa1b1; }
.dur-note { margin-top: 12px; border-top: 1px dashed #eef0f5; padding-top: 8px; }
@media (max-width: 680px) {
  .recent-table { display: none; }
  .recent-mobile { display: block; }
  .svg-chart { height: 160px; }
  .chart-axis { overflow: hidden; }
  .chart-axis span:nth-child(even):not(:last-child) { display: none; }
}
</style>

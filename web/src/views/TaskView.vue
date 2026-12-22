<template>
  <div class="task-page">
    <!-- 顶部：项目选择 + 状态筛选 -->
    <div class="toolbar panel">
      <el-select v-model="projectId" placeholder="全部项目（全局）" clearable style="width: 220px" @change="onProjectChange">
        <el-option label="全部项目（全局）" :value="null" />
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
      <el-radio-group v-model="statusFilter" size="small" @change="load(1)">
        <el-radio-button value="">全部</el-radio-button>
        <el-radio-button value="running">执行中</el-radio-button>
        <el-radio-button value="success">通过</el-radio-button>
        <el-radio-button value="failed">失败</el-radio-button>
        <el-radio-button value="error">异常</el-radio-button>
      </el-radio-group>
      <span class="tip">批量执行（含定时回归）的任务都会出现在这里，执行中的任务每 3 秒自动刷新</span>
    </div>

    <div v-if="projectId" class="toolbar panel">
      <span>手动套件执行环境</span>
      <EnvironmentSelect v-model="suiteEnvironmentId" :environments="environments" :loading="environmentLoading"
        :disabled="environmentFailed" style="width: min(100%, 330px)" />
      <el-button v-if="environmentFailed" link type="primary" @click="reloadEnvironments">重试加载环境</el-button>
    </div>
    <RegressionSuites :project-id="projectId" :suites="suites" :environment-id="suiteEnvironmentId"
      :run-disabled="environmentLoading || environmentFailed || unavailableEnvironment(suiteEnvironmentId)"
      @changed="loadSuites" @submitted="reloadAfterSubmit" />

    <!-- 定时回归计划 -->
    <div class="panel sched-panel">
      <div class="sched-head">
        <h3>定时回归计划</h3>
        <span class="tip">{{ projectId ? '到点由后台 Worker 自动触发批量回归；要求 Worker 一直保持运行' : '定时计划按项目配置，请先在上方选择项目' }}</span>
        <el-button size="small" type="primary" :icon="Plus" :disabled="!projectId" @click="openSchedDlg()">
          新建计划
        </el-button>
      </div>
      <el-table v-if="schedules.length" :data="schedules" size="small">
        <el-table-column prop="name" label="计划名" min-width="140" show-overflow-tooltip />
        <el-table-column label="执行范围" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ suiteName(row.suite_id) }}</template>
        </el-table-column>
        <el-table-column label="环境" min-width="105" show-overflow-tooltip>
          <template #default="{ row }">{{ environmentName(row.environment_id) }}</template>
        </el-table-column>
        <el-table-column prop="cron" label="cron 表达式" width="130">
          <template #default="{ row }"><span class="mono">{{ row.cron }}</span></template>
        </el-table-column>
        <el-table-column label="说明" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ cronDesc(row.cron) || row.description || '-' }}</template>
        </el-table-column>
        <el-table-column label="启用" width="80">
          <template #default="{ row }">
            <el-switch :model-value="row.enabled" @change="(v) => toggleSchedule(row, v)" />
          </template>
        </el-table-column>
        <el-table-column prop="next_fire_at" label="下次执行" width="160">
          <template #default="{ row }">{{ row.enabled ? row.next_fire_at || '计算中…' : '已停用' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" :disabled="scheduleRunning" @click="runNow(row)">立即执行</el-button>
            <el-button link type="primary" size="small" @click="openSchedDlg(row)">编辑</el-button>
            <el-popconfirm title="确定删除该计划？" @confirm="delSchedule(row)">
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-else :description="projectId ? '还没有定时计划，点击右上角新建' : '请先选择项目'" :image-size="60" />

      <!-- 计划创建/编辑弹窗 -->
      <el-dialog v-model="schedDlgVisible" :title="schedEditing ? '编辑计划' : '新建定时计划'" width="480px">
        <el-form label-width="90px">
          <el-form-item label="计划名">
            <el-input v-model="schedForm.name" placeholder="如：每日全量回归" />
          </el-form-item>
          <el-form-item label="执行范围">
            <el-select v-model="schedForm.suite_id" clearable :disabled="suiteListFailed" placeholder="全部启用用例">
              <el-option v-for="suite in suites" :key="suite.id" :label="suite.name" :value="suite.id" />
            </el-select>
            <el-button v-if="suiteListFailed" link type="primary" @click="loadSuites">重新加载套件</el-button>
          </el-form-item>
          <el-form-item label="执行环境">
            <EnvironmentSelect v-model="schedForm.environment_id" :environments="environments"
              :loading="environmentLoading" :disabled="environmentFailed" />
          </el-form-item>
          <el-form-item label="触发频率">
            <el-radio-group v-model="schedForm.preset">
              <el-radio-button value="daily">每天</el-radio-button>
              <el-radio-button value="hourly">每小时</el-radio-button>
              <el-radio-button value="interval">固定间隔</el-radio-button>
              <el-radio-button value="custom">自定义</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="每天时间" v-if="schedForm.preset === 'daily'">
            <el-time-select v-model="schedForm.time" start="00:00" step="00:30" end="23:30" style="width: 140px" />
            <span class="tip">（每天该时刻执行一次）</span>
          </el-form-item>
          <el-form-item label="每小时第" v-if="schedForm.preset === 'hourly'">
            <el-input-number v-model="schedForm.minute" :min="0" :max="59" style="width: 110px" />
            <span class="tip">分执行（0 = 整点）</span>
          </el-form-item>
          <el-form-item label="每" v-if="schedForm.preset === 'interval'">
            <el-input-number v-model="schedForm.every" :min="1" :max="1440" style="width: 110px" />
            <span class="tip">分钟执行一次</span>
          </el-form-item>
          <el-form-item label="cron" v-if="schedForm.preset === 'custom'">
            <el-input v-model="schedForm.cron" placeholder="5 段：分 时 日 月 周，如 30 2 * * *" class="mono" />
          </el-form-item>
          <el-form-item label="描述" v-if="schedForm.preset === 'custom'">
            <el-input v-model="schedForm.description" placeholder="可选" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="schedDlgVisible = false">取消</el-button>
          <el-button type="primary" :loading="schedSaving"
            :disabled="suiteListFailed || environmentLoading || environmentFailed || unavailableEnvironment(schedForm.environment_id)"
            @click="saveSchedule">保存</el-button>
        </template>
      </el-dialog>
    </div>

    <!-- 任务列表 -->
    <div class="panel table-panel">
      <el-table :data="items" size="small" @row-click="showDetail">
        <el-table-column prop="id" label="#" width="60" />
        <el-table-column prop="name" label="任务" min-width="180" show-overflow-tooltip />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="statusType(row.status)" :class="{ blink: isRunning(row) }">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="150">
          <template #default="{ row }">
            <el-progress
              :percentage="percent(row)"
              :stroke-width="10"
              :status="row.status === 'error' ? 'exception' : undefined"
            />
          </template>
        </el-table-column>
        <el-table-column label="结果" width="170">
          <template #default="{ row }">
            <span v-if="row.done === row.total && row.total" class="mono">
              <span class="ok">{{ row.success }} 过</span> /
              <span class="bad">{{ row.failed }} 败</span> /
              <span class="warn">{{ row.error }} 异常</span>
            </span>
            <span v-else class="mono muted">{{ row.done }}/{{ row.total }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="trigger" label="触发方式" width="90">
          <template #default="{ row }">{{ triggerLabel(row.trigger) }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="提交时间" width="160" />
        <el-table-column prop="finished_at" label="完成时间" width="160">
          <template #default="{ row }">{{ row.finished_at || '-' }}</template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page"
        :page-size="size"
        :total="total"
        layout="prev, pager, next, total"
        class="pager"
        @current-change="load"
      />
      <el-empty v-if="!items.length" :description="projectId ? '暂无任务，去「接口用例」页点「批量执行」' : '暂无任务数据'" :image-size="80" />
    </div>

    <!-- 详情弹窗 -->
    <el-dialog v-model="detailVisible" :title="`任务详情 #${detail?.id || ''}`" width="min(1000px, 96vw)">
      <template v-if="detail">
        <p v-if="detail.environment">执行环境 {{ detail.environment.name }} · {{ detail.environment.base_url || '未配置 Base URL' }}</p>
        <div class="result-head" style="margin-bottom: 10px">
          <el-tag :type="statusType(detail.status)">{{ statusLabel(detail.status) }}</el-tag>
          <el-tag v-if="detail.has_case_snapshot" type="info">用例定义已固定</el-tag>
          <el-tag type="info">共 {{ detail.total }}</el-tag>
          <el-tag type="success">通过 {{ detail.success }}</el-tag>
          <el-tag type="danger">失败 {{ detail.failed }}</el-tag>
          <el-tag type="warning">异常 {{ detail.error }}</el-tag>
          <el-tag v-if="detail.status === 'error' && detail.done < detail.total" type="info">
            未记录结果 {{ detail.total - detail.done }}
          </el-tag>
          <el-tag>通过率 {{ detail.pass_rate }}%</el-tag>
          <el-button link type="primary" @click="$router.push({ path: '/reports', query: { run_id: detail.id } })">
            查看报告
          </el-button>
          <el-button v-if="detail.source_batch_id" link type="primary" @click="showDetail({ id: detail.source_batch_id })">
            原批次 #{{ detail.source_batch_id }}
          </el-button>
          <el-button v-if="detail.can_replay" size="small" type="primary" :loading="replaying" @click="replay">
            复跑原批次
          </el-button>
          <el-button v-if="!isRunning(detail) && (issueCount || isIssueResult(detail))"
            size="small" @click="openFailureDraft()">批次缺陷草稿</el-button>
        </div>
        <div v-if="detail.status === 'error'" class="r-err" style="margin-bottom: 10px">{{ detail.error_message }}</div>
        <el-radio-group v-model="resultFilter" size="small" class="result-filter" aria-label="批次执行结果筛选">
          <el-radio-button value="issues">失败与异常 {{ issueCount }}</el-radio-button>
          <el-radio-button value="all">全部 {{ detail.results.length }}</el-radio-button>
        </el-radio-group>
        <el-table :key="detail.id + ':' + resultFilter" :data="visibleResults" size="small" max-height="420"
          :empty-text="resultFilter === 'issues' && detail.results.length ? '当前没有失败或异常的用例' : '暂无已保存的用例结果'">
          <el-table-column type="expand">
            <template #default="{ row }">
              <div class="step-evidence">
                <p v-if="row.request?.url" class="mono">{{ row.request.method }} {{ row.request.url }}</p>
                <ul v-if="row.assertions?.length">
                  <li v-for="(assertion, index) in row.assertions" :key="index">
                    <strong>{{ assertion.passed ? '通过' : '失败' }}</strong>
                    {{ [assertion.desc, assertion.message].filter(Boolean).join(' · ') }}
                  </li>
                </ul>
                <pre v-if="row.response?.body" class="mono">{{ row.response.body }}</pre>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="case_name" label="用例" min-width="150" />
          <el-table-column label="状态" width="104">
            <template #default="{ row }">
              <el-tag size="small" :type="rowStatusType(row.status)">
                {{ resultStatus(row) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="status_code" label="HTTP" width="70">
            <template #default="{ row }">{{ row.status_code ?? '-' }}</template>
          </el-table-column>
          <el-table-column prop="duration_ms" label="耗时" width="80">
            <template #default="{ row }">{{ row.duration_ms }} ms</template>
          </el-table-column>
          <el-table-column label="断言" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">
              {{ (row.assertions || []).map((a) => (a.passed ? 'PASS ' : 'FAIL ') + (a.desc || a.message || '')).join(' | ') || '-' }}
            </template>
          </el-table-column>
          <el-table-column prop="error_message" label="错误" min-width="140" show-overflow-tooltip />
          <el-table-column label="操作" width="160">
            <template #default="{ row }">
              <el-button v-if="row.case_id" link type="primary" @click="$router.push({
                path: '/cases', query: { project_id: detail.project_id, case_id: row.case_id },
              })">打开用例</el-button>
              <el-button v-if="isIssueResult(row)" link type="primary" @click="openFailureDraft(row)">缺陷草稿</el-button>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </el-dialog>
    <FailureDraftDialog v-if="failureDraft" :source="failureDraft" @close="failureDraft = null" />
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { apiProjects } from '@/api/case'
import {
  apiBatchRunDetail, apiBatchRuns, apiCreateSchedule, apiDeleteSchedule, apiReplayBatch,
  apiRunScheduleNow, apiSchedules, apiSuites, apiUpdateSchedule,
} from '@/api/task'
import { isIssueResult, resultStatus } from '@/utils/failureDraft'
import RegressionSuites from './RegressionSuites.vue'
import EnvironmentSelect from './EnvironmentSelect.vue'
import FailureDraftDialog from './FailureDraftDialog.vue'
import { useEnvironments } from './useEnvironments'

// ---------- 任务列表 ----------
const projects = ref([])
const route = useRoute()
const projectId = ref(null)
const suiteEnvironmentId = ref(0)
const { environments, loading: environmentLoading, failed: environmentFailed,
  reload: reloadEnvironments } = useEnvironments(projectId)
const statusFilter = ref('')
const items = ref([])
const page = ref(1)
const size = 15
const total = ref(0)

const detailVisible = ref(false)
const detail = ref(null)
const resultFilter = ref('all')
const replaying = ref(false)
const failureDraft = ref(null)
const issues = computed(() => (detail.value?.results || []).filter(isIssueResult))
const issueCount = computed(() => issues.value.length)
const visibleResults = computed(() => resultFilter.value === 'issues' ? issues.value : (detail.value?.results || []))
let listRequest = 0
let detailRequest = 0

const STATUS_LABELS = { pending: '排队中', running: '执行中', success: '通过', failed: '失败', error: '异常' }
const statusLabel = (s) => STATUS_LABELS[s] || s
const statusType = (s) =>
  ({ pending: 'info', running: 'primary', success: 'success', failed: 'danger', error: 'warning' }[s] || 'info')
const rowStatusType = (s) => (s === 'success' ? 'success' : s === 'failed' ? 'danger' : 'warning')
const triggerLabel = (trigger) => ({ manual: '手动', scheduled: '定时', replay: '复跑', ci: 'CI 回归' }[trigger] || trigger)
const isRunning = (row) => ['pending', 'running'].includes(row.status)
const percent = (row) => (row.total ? Math.round(((row.done || 0) / row.total) * 100) : 0)

async function loadProjects() {
  const id = Number(route.query.run_id)
  const [projectResult, detailResult] = await Promise.allSettled([
    apiProjects(),
    Number.isSafeInteger(id) && id > 0 ? apiBatchRunDetail(id) : null,
  ])
  if (projectResult.status === 'fulfilled') projects.value = projectResult.value
  const target = detailResult.status === 'fulfilled' ? detailResult.value : null
  projectId.value = target
    ? (projects.value.some(item => item.id === target.project_id) ? target.project_id : null)
    : (projects.value[0]?.id ?? null)
  onProjectChange()
  if (target) presentDetail(target)
}

function onProjectChange() {
  suiteEnvironmentId.value = 0
  schedDlgVisible.value = false
  detailVisible.value = false
  detailRequest++
  items.value = []
  total.value = 0
  schedules.value = []
  suites.value = []
  load(1)
  loadSchedules()
  loadSuites()
}

async function load(p = 1) {
  const generation = ++listRequest
  page.value = p
  try {
    const d = await apiBatchRuns(projectId.value, {
      page: p,
      page_size: size,
      status: statusFilter.value || undefined,
    })
    if (generation === listRequest) {
      items.value = d.items
      total.value = d.total
    }
  } catch { /* 请求层已提示 */ }
}

async function showDetail(row, refresh = false) {
  const generation = refresh ? detailRequest : ++detailRequest
  try {
    const data = await apiBatchRunDetail(row.id)
    if (generation === detailRequest && (!refresh || (detailVisible.value && detail.value?.id === row.id))) {
      if (refresh) detail.value = data
      else presentDetail(data)
    }
  } catch { /* 请求层已提示 */ }
}

function presentDetail(data) {
  detail.value = data
  resultFilter.value = isIssueResult(data) ? 'issues' : 'all'
  detailVisible.value = true
}

function openFailureDraft(result) {
  const batch = detail.value
  if (!batch) return
  const projectName = projects.value.find(project => project.id === batch.project_id)?.name
  failureDraft.value = { projectName, batch, result }
}

async function replay() {
  const source = detail.value
  if (!source?.can_replay || replaying.value) return
  const generation = detailRequest
  replaying.value = true
  try {
    const environment = [source.environment?.name, source.environment?.base_url].filter(Boolean).join(' · ')
    await ElMessageBox.confirm(
      `将在「${environment || '原执行环境'}」按原顺序运行 ${source.total} 条用例，使用当前保存的用例内容。请先确认上一次写请求对测试数据的影响。`,
      `复跑批次 #${source.id}`, { type: 'warning', confirmButtonText: '确认复跑' },
    )
    const run = await apiReplayBatch(source.id)
    ElMessage.success(`复跑批次 #${run.id} 已提交`)
    if (generation === detailRequest && detailVisible.value && detail.value?.id === source.id) {
      reloadAfterSubmit()
      await showDetail(run)
    }
  } catch { /* 用户取消或请求层已提示 */ }
  finally { replaying.value = false }
}

// 列表里存在执行中的任务时自动刷新（详情弹窗打开时也刷新）
const hasRunning = computed(() => items.value.some(isRunning))
let timer = null
let refreshing = false
onMounted(async () => {
  await loadProjects()
  timer = setInterval(async () => {
    if (refreshing) return
    refreshing = true
    try {
      if (hasRunning.value) await load(page.value)
      if (detailVisible.value && detail.value && isRunning(detail.value)) await showDetail(detail.value, true)
    } finally { refreshing = false }
  }, 3000)
})
onUnmounted(() => { if (timer) clearInterval(timer) })

// ---------- 定时回归计划 ----------
const schedules = ref([])
const suites = ref([])
const suiteListFailed = ref(false)
const schedDlgVisible = ref(false)
const schedEditing = ref(null)
const schedSaving = ref(false)
const scheduleRunning = ref(false)
const newSchedule = () => ({ name: '', preset: 'daily', time: '02:00', minute: 0, every: 30,
  cron: '', description: '', suite_id: null, environment_id: 0 })
const schedForm = ref(newSchedule())
let scheduleRequest = 0
let suiteRequest = 0

function suiteName(id) {
  if (id == null) return '全部启用用例'
  return suites.value.find(suite => suite.id === id)?.name || `套件 #${id}`
}

function environmentName(id) {
  return id ? environments.value.find(item => item.id === id)?.name || `环境 #${id}` : '项目默认'
}

function unavailableEnvironment(id) {
  return Boolean(id && !environments.value.some(item => item.id === id))
}

async function loadSuites() {
  const generation = ++suiteRequest
  suiteListFailed.value = false
  if (!projectId.value) return
  try {
    const rows = await apiSuites(projectId.value)
    if (generation === suiteRequest) suites.value = rows
  } catch {
    if (generation === suiteRequest) suiteListFailed.value = true
  }
}

async function loadSchedules() {
  const generation = ++scheduleRequest
  if (!projectId.value) return
  try {
    const rows = await apiSchedules(projectId.value)
    if (generation === scheduleRequest) schedules.value = rows
  } catch { /* 请求层已提示 */ }
}

/** 把常见 cron 翻译成人话（识别不了就返回空，回退到 description 字段） */
function cronDesc(cron) {
  const p = (cron || '').trim().split(/\s+/)
  if (p.length !== 5) return ''
  const [m, h, dom, mon, dow] = p
  if (/^\d+$/.test(m) && /^\d+$/.test(h) && dom === '*' && mon === '*' && dow === '*') {
    return `每天 ${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
  }
  if (h === '*' && /^\d+$/.test(m) && dom === '*' && mon === '*' && dow === '*') {
    return `每小时第 ${m} 分`
  }
  if (h === '*' && /^\*\/(\d+)$/.test(m)) {
    return `每 ${m.replace('*/', '')} 分钟`
  }
  return ''
}

function buildCron() {
  const f = schedForm.value
  if (f.preset === 'daily') {
    const [h, m] = (f.time || '02:00').split(':')
    return { cron: `${Number(m)} ${Number(h)} * * *`, description: `每天 ${f.time}` }
  }
  if (f.preset === 'hourly') return { cron: `${f.minute} * * * *`, description: `每小时第 ${f.minute} 分` }
  if (f.preset === 'interval') return { cron: `*/${f.every} * * * *`, description: `每 ${f.every} 分钟` }
  return { cron: f.cron.trim(), description: f.description.trim() }
}

function openSchedDlg(row = null) {
  schedEditing.value = row
  if (row) {
    schedForm.value = {
      name: row.name, preset: 'custom', time: '02:00', minute: 0,
      every: 30, cron: row.cron, description: row.description || '', suite_id: row.suite_id ?? null,
      environment_id: row.environment_id || 0,
    }
  } else {
    schedForm.value = newSchedule()
  }
  schedDlgVisible.value = true
}

async function saveSchedule() {
  if (schedSaving.value || suiteListFailed.value || environmentLoading.value || environmentFailed.value
      || unavailableEnvironment(schedForm.value.environment_id)) return
  const f = schedForm.value
  if (!f.name.trim()) { ElMessage.warning('请填写计划名'); return }
  const { cron, description } = buildCron()
  if (!cron) { ElMessage.warning('请填写完整触发配置'); return }
  schedSaving.value = true
  try {
    const payload = { name: f.name.trim(), cron, description,
      enabled: schedEditing.value?.enabled ?? true, suite_id: f.suite_id || null, environment_id: f.environment_id || null }
    if (schedEditing.value) {
      await apiUpdateSchedule(schedEditing.value.id, payload)
    } else {
      await apiCreateSchedule(projectId.value, payload)
    }
    schedDlgVisible.value = false
    ElMessage.success('已保存')
    loadSchedules()
  } catch (e) {
    /* 已提示 */
  } finally {
    schedSaving.value = false
  }
}

async function toggleSchedule(row, enabled) {
  try {
    await apiUpdateSchedule(row.id, { name: row.name, cron: row.cron, description: row.description, enabled })
    loadSchedules()
  } catch { /* 请求层已提示 */ }
}

function reloadAfterSubmit() {
  statusFilter.value = ''
  load(1)
}

async function runNow(row) {
  if (scheduleRunning.value) return
  scheduleRunning.value = true
  try {
    await ElMessageBox.confirm(`立即执行「${row.name}」？范围：${suiteName(row.suite_id)}。环境：${environmentName(row.environment_id)}。`,
      '提示', { type: 'info' })
  } catch {
    scheduleRunning.value = false
    return
  }
  try {
    await apiRunScheduleNow(row.id)
    ElMessage.success('已触发，任务列表可查看进度')
  } catch (e) {
    /* 已提示 */
  } finally {
    scheduleRunning.value = false
    reloadAfterSubmit()
  }
}

async function delSchedule(row) {
  await apiDeleteSchedule(row.id)
  ElMessage.success('已删除')
  loadSchedules()
}
</script>

<style scoped>
.task-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.panel {
  background: #fff;
  border: 1px solid #e6e8ef;
  border-radius: 8px;
}
.toolbar {
  padding: 12px 16px;
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}
.tip {
  font-size: 12px;
  color: #6f7689;
}
.sched-panel {
  padding: 12px 16px 16px;
}
.sched-head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}
.sched-head h3 {
  margin: 0;
  font-size: 15px;
}
.sched-head .tip {
  flex: 1;
}
.table-panel {
  padding: 12px 16px 16px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.mono {
  font-family: Consolas, Monaco, monospace;
  font-size: 12px;
}
.ok { color: #2fa35c; }
.bad { color: #d94f4f; }
.warn { color: #d9902f; }
.muted { color: #9aa1b2; }
.result-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.result-filter { margin-bottom: 8px; }
.step-evidence { padding: 6px 16px 12px; overflow-wrap: anywhere; }
.step-evidence ul { padding-left: 20px; }
.step-evidence pre { max-height: 180px; overflow: auto; white-space: pre-wrap; }
.r-err {
  font-size: 12px;
  color: #e6a23c;
}
.blink {
  animation: blink 1.2s ease-in-out infinite;
}
@keyframes blink {
  50% { opacity: 0.45; }
}
</style>

<template>
  <div class="report-page">
    <el-card shadow="never" class="head">
      <template #header>
        <div class="card-head">
          <span>测试报告</span>
          <el-button link type="primary" @click="$router.push('/tasks')">去任务调度页 →</el-button>
        </div>
      </template>
      <div class="toolbar">
        <el-select v-model="projectId" placeholder="全部项目（全局）" clearable style="width: 220px" @change="loadList(1)">
          <el-option label="全部项目（全局）" :value="null" />
          <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
        </el-select>
        <span class="tip">选择批次查看报告、下载 HTML 或对比历史结果。</span>
      </div>
    </el-card>

    <el-row :gutter="16">
      <!-- 左：任务列表 -->
      <el-col :xs="24" :sm="24" :lg="8">
        <el-card v-loading="listLoading" shadow="never" class="list-card">
          <template #header>批量任务（含定时回归）</template>
          <el-alert v-if="listFailed" title="无法加载批次列表" type="error" :closable="false">
            <el-button link type="primary" @click="loadList(page)">重试</el-button>
          </el-alert>
          <button
            v-for="r in reports"
            :key="r.id"
            type="button"
            class="report-item"
            :class="{ active: currentId === r.id }"
            :aria-current="currentId === r.id ? 'true' : undefined"
            @click="selectReport(r.id)"
          >
            <div class="r-line">
              <el-tag size="small" :type="statusType(r.status)">{{ statusLabel(r.status) }}</el-tag>
              <span class="r-name">{{ r.name }}</span>
            </div>
            <div class="r-meta mono">
              #{{ r.id }} · {{ r.done }}/{{ r.total }} 已记录 · {{ r.created_at }}
            </div>
          </button>
          <el-pagination v-if="total > pageSize" :current-page="page" :page-size="pageSize" :total="total"
            layout="prev, pager, next" small :pager-count="5" class="report-pagination" @current-change="loadList" />
          <el-empty v-if="!listLoading && !listFailed && !reports.length"
            description="暂无报告，先去批量执行" :image-size="70" />
        </el-card>
      </el-col>

      <!-- 右：报告预览 -->
      <el-col :xs="24" :sm="24" :lg="16" :class="{ 'mobile-preview': currentId }">
        <el-card shadow="never" class="preview-card">
          <template #header>
            <div class="card-head">
              <span>报告预览{{ current ? ` · #${current.id}` : '' }}</span>
              <div v-if="current" class="preview-actions">
                <el-button link type="primary" @click="$router.push({ path: '/tasks', query: { run_id: current.id } })">
                  {{ ['failed', 'error'].includes(current.status) ? '排查失败' : '任务详情' }}
                </el-button>
                <el-button v-if="['success', 'failed', 'error'].includes(current.status) && current.done > 0"
                  size="small" @click="compareRunId = current.id">对比批次</el-button>
                <el-button size="small" type="primary" :loading="downloading" @click="downloadReport">下载 HTML</el-button>
              </div>
            </div>
          </template>
          <iframe v-if="reportHtml" :srcdoc="reportHtml" sandbox title="测试报告预览" class="report-frame" />
          <el-empty v-else :description="previewLoading ? '正在加载报告' : (currentId ? '报告暂未加载' : '选择一条任务查看报告')"
            :image-size="90">
            <el-button v-if="currentId && !previewLoading" @click="selectReport(currentId)">重新加载</el-button>
          </el-empty>
        </el-card>
      </el-col>
    </el-row>
    <BatchComparisonDialog v-if="compareRunId" :run-id="compareRunId" @close="compareRunId = null" />
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { apiProjects } from '@/api/case'
import { apiBatchRun, apiBatchRuns } from '@/api/task'
import { apiReportHtml } from '@/api/stats'
import BatchComparisonDialog from './BatchComparisonDialog.vue'

const route = useRoute()
const projects = ref([])
const projectId = ref(null)
const reports = ref([])
const page = ref(1)
const pageSize = 15
const total = ref(0)
const listLoading = ref(false)
const listFailed = ref(false)
const current = ref(null)
const currentId = ref(null)
const reportHtml = ref('')
const previewLoading = ref(false)
const downloading = ref(false)
const compareRunId = ref(null)
let listRequest = 0
let previewRequest = 0

const statusLabel = (s) => ({ pending: '排队中', running: '执行中', success: '通过', failed: '失败', error: '异常' }[s] || s)
const statusType = (s) => ({ pending: 'info', running: 'primary', success: 'success', failed: 'danger', error: 'warning' }[s] || 'info')

async function loadList(nextPage = 1, target = null) {
  const generation = ++listRequest
  previewRequest++
  page.value = nextPage
  listLoading.value = true
  listFailed.value = false
  previewLoading.value = false
  currentId.value = null
  current.value = null
  reportHtml.value = ''
  reports.value = []
  try {
    const data = await apiBatchRuns(projectId.value, { page: nextPage, page_size: pageSize })
    if (generation !== listRequest) return
    reports.value = data.items
    total.value = data.total
  } catch {
    if (generation === listRequest) {
      total.value = 0
      listFailed.value = true
    }
    return
  } finally {
    if (generation === listRequest) listLoading.value = false
  }
  if (target?.id) {
    if (!reports.value.some(r => r.id === target.id)) reports.value.unshift(target)
    await selectReport(target.id)
  }
}

async function selectReport(id) {
  const generation = ++previewRequest
  currentId.value = id
  current.value = reports.value.find((r) => r.id === id) || null
  reportHtml.value = ''
  previewLoading.value = true
  const [summary, html] = await Promise.allSettled([apiBatchRun(id), apiReportHtml(id)])
  if (generation !== previewRequest) return
  if (summary.status === 'fulfilled') {
    current.value = summary.value
    const reportIndex = reports.value.findIndex(report => report.id === id)
    if (reportIndex >= 0) reports.value[reportIndex] = summary.value
  }
  if (html.status === 'fulfilled') reportHtml.value = html.value
  previewLoading.value = false
}

async function downloadReport() {
  if (!currentId.value || downloading.value) return
  const id = currentId.value
  downloading.value = true
  try {
    const html = await apiReportHtml(id, true)
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `qa-report-${id}.html`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('报告已下载')
  } catch (e) {
    /* 已提示 */
  } finally {
    downloading.value = false
  }
}

onMounted(async () => {
  const id = Number(route.query.run_id)
  const [projectResult, batchResult] = await Promise.allSettled([
    apiProjects(),
    Number.isSafeInteger(id) && id > 0 ? apiBatchRun(id) : null,
  ])
  if (projectResult.status === 'fulfilled') projects.value = projectResult.value
  const target = batchResult.status === 'fulfilled' ? batchResult.value : null
  projectId.value = target?.project_id ?? projects.value[0]?.id ?? null
  await loadList(1, target)
})
</script>

<style scoped>
.report-page { display: flex; flex-direction: column; gap: 16px; }
.head { border-radius: 10px; }
.card-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
.preview-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.preview-actions .el-button { margin-left: 0; }
.toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; }
.report-page :deep(.el-row) { row-gap: 12px; }
.tip { font-size: 12px; color: #6f7689; }
.list-card, .preview-card { border-radius: 10px; }
.report-item {
  display: block;
  width: 100%;
  text-align: left;
  color: inherit;
  background: #fff;
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
  border: 1px solid transparent;
  margin-bottom: 8px;
}
.report-item:hover { background: #f7f8fa; }
.report-item.active { background: #eef0ff; border-color: #dcdffb; }
.report-pagination { justify-content: center; margin-top: 10px; }
.r-line { display: flex; align-items: center; gap: 8px; }
.r-name { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.r-meta { color: #8f96a8; font-size: 11px; margin-top: 5px; }
.mono { font-family: Consolas, Monaco, monospace; }
.report-frame { width: 100%; height: 620px; border: 1px solid #eef0f5; border-radius: 6px; background: #fff; }
@media (max-width: 1199px) {
  .mobile-preview { order: -1; }
  .report-frame { height: 65vh; }
}
</style>

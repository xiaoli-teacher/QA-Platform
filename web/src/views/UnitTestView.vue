<template>
  <div class="ut-page">
    <el-alert v-if="!userStore.isAdmin" title="代码执行仅向管理员开放；你可以管理自己项目中的单元测试草稿。" type="info" :closable="false" />
    <!-- 顶部工具栏 -->
    <div class="toolbar panel">
      <el-select v-model="projectId" placeholder="请选择项目" style="width: 220px" :disabled="busy" @change="onProjectChange">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
      <el-button size="small" type="primary" plain :icon="Plus" :disabled="!projectId || busy" @click="createCase">
        新建用例
      </el-button>
      <el-button size="small" :disabled="!currentId || busy || !userStore.isAdmin" :loading="debugging" @click="debugRun">
        试跑草稿
      </el-button>
      <span class="tip">Python 单元测试（pytest）：写 test_ 开头的函数，平台在隔离环境执行并统计通过/失败</span>
    </div>

    <el-row :gutter="16" v-if="projectId">
      <!-- 左：用例列表 -->
      <el-col :span="6">
        <el-card shadow="never" class="list-card">
          <template #header>单元测试用例</template>
          <div
            v-for="c in cases"
            :key="c.id"
            class="ut-item"
            :class="{ active: currentId === c.id }"
            @click="selectCase(c.id)"
          >
            <div class="s-line">
              <el-tag size="small" type="primary">PY</el-tag>
              <span class="s-name">{{ c.name }}</span>
            </div>
            <div class="s-meta">{{ c.updated_at }}</div>
          </div>
          <el-empty v-if="!cases.length" description="还没有用例，点右上角新建" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 右：编辑器 + 结果 -->
      <el-col :span="18">
        <el-card shadow="never" class="editor-card" v-loading="opening">
          <template #header>
            <div class="card-head">
              <span>{{ current ? `编辑 · ${current.name}` : '编辑单元测试' }}</span>
              <div>
                <el-button link type="danger" :disabled="!currentId || busy" @click="removeCase">删除</el-button>
                <el-button link type="primary" :disabled="!currentId" @click="showHistory">执行历史</el-button>
                <el-button size="small" :loading="saving" :disabled="!currentId || busy" @click="save(false)">保存</el-button>
                <el-button size="small" type="primary" :loading="running" :disabled="!currentId || busy || !userStore.isAdmin" @click="saveAndRun">
                  保存并运行
                </el-button>
              </div>
            </div>
          </template>

          <div v-if="current" class="editor-body">
            <div class="form-line">
              <el-form-item label="用例名">
                <el-input v-model="current.name" size="small" placeholder="用例名称" style="width: 260px" :disabled="busy" />
              </el-form-item>
              <el-form-item label="描述">
                <el-input v-model="current.description" size="small" placeholder="可选" style="width: 320px" :disabled="busy" />
              </el-form-item>
            </div>
            <div class="code-label">
              测试代码（pytest 风格）
              <span class="muted">函数名以 test_ 开头；可用 assert 断言。在隔离临时目录运行，最长 30s。</span>
            </div>
            <el-input
              v-model="current.code"
              type="textarea"
              :rows="16"
              class="mono code-input"
              :disabled="busy"
              spellcheck="false"
              placeholder="def test_example():\n    assert 1 + 1 == 2"
            />
          </div>
          <el-empty v-else description="从左侧选择用例，或点右上角新建" :image-size="80" />
        </el-card>

        <!-- 运行结果 -->
        <el-card v-if="result" shadow="never" class="output-card">
          <template #header>
            <div class="card-head">
              <div class="out-head">
                <el-tag :type="outType(result.status)" size="small">{{ outLabel(result.status) }}</el-tag>
                <span class="stat">通过 <b class="green">{{ result.passed }}</b></span>
                <span class="stat">失败 <b class="red">{{ result.failed }}</b></span>
                <span class="stat">错误 <b class="red">{{ result.errors }}</b></span>
                <span class="stat">跳过 <b>{{ result.skipped }}</b></span>
                <span class="stat">合计 {{ result.total }}</span>
                <span class="mono muted">{{ result.duration_ms }} ms</span>
              </div>
            </div>
          </template>
          <div v-if="result.message" class="out-error mono">{{ result.message }}</div>
          <pre class="mono out-pre">{{ result.output || '(无输出)' }}</pre>
        </el-card>
      </el-col>
    </el-row>

    <el-empty v-if="!projectId" description="请选择项目后查看单元测试用例" :image-size="100" />

    <!-- 历史弹窗 -->
    <el-dialog v-model="historyVisible" title="执行历史" width="820px">
      <el-table :data="history" size="small" max-height="420" @row-click="showRunDetail">
        <el-table-column prop="id" label="#" width="60" />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="outType(row.status)">{{ outLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="passed" label="通过" width="70" />
        <el-table-column prop="failed" label="失败" width="70" />
        <el-table-column prop="errors" label="错误" width="70" />
        <el-table-column prop="total" label="合计" width="70" />
        <el-table-column prop="duration_ms" label="耗时" width="90">
          <template #default="{ row }">{{ row.duration_ms }} ms</template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="150" />
      </el-table>
      <el-empty v-if="!history.length" description="暂无执行记录" :image-size="60" />
    </el-dialog>

    <!-- 历史详情 -->
    <el-dialog v-model="runDetailVisible" :title="`运行详情 #${runDetail?.id || ''}`" width="820px">
      <div class="out-head" style="margin-bottom: 10px">
        <el-tag :type="outType(runDetail?.status)" size="small">{{ outLabel(runDetail?.status) }}</el-tag>
        <span class="stat">通过 <b class="green">{{ runDetail?.passed }}</b></span>
        <span class="stat">失败 <b class="red">{{ runDetail?.failed }}</b></span>
        <span class="mono muted">{{ runDetail?.duration_ms }} ms · {{ runDetail?.created_at }}</span>
      </div>
      <pre class="mono out-pre">{{ runDetail?.output || '(无输出)' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { apiProjects } from '@/api/case'
import { useUserStore } from '@/stores/user'
import {
  apiCreateUnitTest, apiDebugUnitTest, apiDeleteUnitTest, apiRunUnitTest,
  apiUnitTestCase, apiUnitTestCases, apiUnitTestRunDetail, apiUnitTestRuns, apiUpdateUnitTest,
} from '@/api/unitTest'

const DEFAULT_CODE = `def test_example():
    """示例：断言 1+1=2。改成你自己的 pytest 用例。"""
    assert 1 + 1 == 2


def test_string():
    assert "hello".upper() == "HELLO"
`

const projects = ref([])
const userStore = useUserStore()
const projectId = ref(null)
const cases = ref([])
const current = ref(null)
const currentId = ref(null)
const saving = ref(false)
const running = ref(false)
const debugging = ref(false)
const opening = ref(false)
const busy = computed(() => saving.value || running.value || debugging.value || opening.value)
const result = ref(null)

const historyVisible = ref(false)
const history = ref([])
const runDetailVisible = ref(false)
const runDetail = ref(null)

const outLabel = (s) => ({ success: '通过', failed: '有失败', error: '异常' }[s] || s)
const outType = (s) => ({ success: 'success', failed: 'danger', error: 'warning' }[s] || 'info')

async function onProjectChange() {
  current.value = null
  currentId.value = null
  result.value = null
  if (!projectId.value) { cases.value = []; return }
  cases.value = await apiUnitTestCases(projectId.value)
}

async function selectCase(id) {
  if (busy.value) return
  opening.value = true
  try {
    const selected = await apiUnitTestCase(id)
    current.value = selected
    currentId.value = selected.id
    result.value = null
  } catch { /* 请求层已提示 */ }
  finally { opening.value = false }
}

async function createCase() {
  if (busy.value || !projectId.value) return
  const { value: name } = await ElMessageBox.prompt('给用例起个名字', '新建单元测试', {
    inputPlaceholder: '如：用户服务单元测试',
    inputPattern: /\S+/,
    inputErrorMessage: '名称不能为空',
  }).catch(() => ({ value: null }))
  if (!name) return
  const c = await apiCreateUnitTest(projectId.value, { name: name.trim(), code: DEFAULT_CODE, description: '' })
  await onProjectChange()
  await selectCase(c.id)
  ElMessage.success('已创建，可在右侧编辑测试代码')
}

async function save(silent = false) {
  if (saving.value || !currentId.value) return false
  saving.value = true
  try {
    const s = await apiUpdateUnitTest(currentId.value, { ...current.value })
    current.value = s
    if (!silent) ElMessage.success('已保存')
    await refreshList().catch(() => { /* 列表刷新失败不影响保存结果 */ })
    return true
  } catch (e) {
    /* 已提示 */
    return false
  } finally {
    saving.value = false
  }
}

async function saveAndRun() {
  if (busy.value || !currentId.value || !userStore.isAdmin) return
  const id = currentId.value
  running.value = true
  try {
    if (!await save(true)) return
    result.value = (await apiRunUnitTest(id)).result
  } catch (e) { /* 已提示 */ } finally {
    running.value = false
  }
}

async function debugRun() {
  if (busy.value || !currentId.value || !userStore.isAdmin) return
  debugging.value = true
  try {
    result.value = await apiDebugUnitTest({ code: current.value?.code || '', timeout: 30 })
  } catch (e) { /* 已提示 */ } finally {
    debugging.value = false
  }
}

async function showHistory() {
  history.value = await apiUnitTestRuns(currentId.value)
  historyVisible.value = true
}

async function showRunDetail(row) {
  runDetail.value = await apiUnitTestRunDetail(row.id)
  runDetailVisible.value = true
}

async function removeCase() {
  if (busy.value || !currentId.value) return
  await ElMessageBox.confirm(
    `确定删除用例「${current.value?.name}」？执行历史会一并删除`, '提示', { type: 'warning' },
  )
  await apiDeleteUnitTest(currentId.value)
  ElMessage.success('已删除')
  await onProjectChange()
}

async function refreshList() {
  if (!projectId.value) return
  cases.value = await apiUnitTestCases(projectId.value)
}

onMounted(async () => {
  projects.value = await apiProjects()
  if (projects.value.length) {
    projectId.value = projects.value[0].id
    await onProjectChange()
  }
})
</script>

<style scoped>
.ut-page { display: flex; flex-direction: column; gap: 16px; }
.panel { background: #fff; border: 1px solid #e6e8ef; border-radius: 8px; }
.toolbar { padding: 12px 16px; display: flex; align-items: center; gap: 14px; }
.tip { font-size: 12px; color: #6f7689; }
.list-card, .editor-card, .output-card { border-radius: 10px; }
.ut-item { padding: 10px 12px; border-radius: 6px; cursor: pointer; border: 1px solid transparent; margin-bottom: 8px; }
.ut-item:hover { background: #f7f8fa; }
.ut-item.active { background: #eef0ff; border-color: #dcdffb; }
.s-line { display: flex; align-items: center; gap: 8px; }
.s-name { font-size: 13px; font-weight: 550; }
.s-meta { color: #8f96a8; font-size: 11px; margin-top: 5px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.editor-body { display: flex; flex-direction: column; gap: 6px; }
.form-line { display: flex; gap: 16px; flex-wrap: wrap; }
.code-label { font-size: 12px; color: #6f7689; }
.muted { color: #9aa1b2; margin-left: 8px; }
.mono { font-family: Consolas, Monaco, monospace; font-size: 12px; }
.code-input :deep(.el-textarea__inner) { line-height: 1.6; }
.out-head { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.stat { font-size: 12px; color: #6f7689; }
.stat b { font-size: 13px; }
.green { color: #18a058; }
.red { color: #d03050; }
.out-error {
  background: #fdf2f2; border: 1px solid #f5c2c2; border-radius: 6px;
  padding: 10px 12px; margin-bottom: 10px; color: #c0392b; white-space: pre-wrap;
}
.out-pre {
  margin: 0; background: #f7f8fa; border: 1px solid #eef0f5; border-radius: 6px;
  padding: 10px 12px; white-space: pre-wrap; max-height: 320px; overflow: auto; line-height: 1.6;
}
</style>

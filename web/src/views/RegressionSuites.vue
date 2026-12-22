<template>
  <section class="suite-panel">
    <header>
      <h3>回归套件</h3>
      <el-button size="small" type="primary" :disabled="!projectId" @click="openEditor()">新建套件</el-button>
    </header>
    <el-table v-if="suites.length" :data="suites" size="small">
      <el-table-column prop="name" label="套件" min-width="140" />
      <el-table-column label="用例数" width="85">
        <template #default="{ row }">{{ row.case_ids.length }}</template>
      </el-table-column>
      <el-table-column label="操作" width="240">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="runningId !== null || runDisabled" @click="run(row)">执行</el-button>
          <el-button link type="primary" @click="openEditor(row)">编辑</el-button>
          <el-button link type="primary" @click="ciSuite = row">CI 接入</el-button>
          <el-popconfirm title="确认删除这个套件？" @confirm="remove(row)">
            <template #reference><el-button link type="danger">删除</el-button></template>
          </el-popconfirm>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-else :description="projectId ? '还没有套件，可先创建一组冒烟回归用例' : '请选择项目'"
      :image-size="52" />

    <el-dialog v-model="visible" :title="editingId ? '编辑套件' : '新建套件'" width="min(560px, 96vw)"
      :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <el-form label-position="top">
        <el-form-item label="套件名称">
          <el-input v-model="name" maxlength="80" placeholder="例如核心接口冒烟回归" />
        </el-form-item>
        <el-form-item label="添加启用中的接口用例">
          <el-select v-model="caseIds" multiple filterable collapse-tags
            :multiple-limit="200" :loading="loadingCases" placeholder="搜索用例名称">
            <el-option v-for="item in cases" :key="item.id" :value="item.id" :disabled="!item.enabled"
              :label="caseLabel(item.id)" />
          </el-select>
          <el-button v-if="casesFailed" link type="primary" @click="loadCases">重新加载用例</el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="invalidCases" title="部分用例已停用或删除，请先从套件移除。" type="warning" :closable="false" />
      <ol v-if="caseIds.length" class="case-order" aria-label="套件执行顺序">
        <li v-for="(id, index) in caseIds" :key="id">
          <span>{{ caseLabel(id) }}</span>
          <div class="case-actions">
            <el-button link :disabled="index === 0" :aria-label="'上移 ' + caseLabel(id)" @click="move(index, -1)">上移</el-button>
            <el-button link :disabled="index === caseIds.length - 1" :aria-label="'下移 ' + caseLabel(id)"
              @click="move(index, 1)">下移</el-button>
            <el-button link type="danger" @click="caseIds.splice(index, 1)">移除</el-button>
          </div>
        </li>
      </ol>
      <template #footer>
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving"
          :disabled="!name.trim() || !caseIds.length || invalidCases || loadingCases || casesFailed" @click="save">保存</el-button>
      </template>
    </el-dialog>
    <el-dialog :model-value="Boolean(ciSuite)" title="CI 回归接入" width="min(760px, 96vw)" @close="ciSuite = null">
      <p>将命令加入构建流程。执行前在 CI 环境配置 QA_CI_TOKEN，或 QA_CI_USERNAME 和 QA_CI_PASSWORD。</p>
      <el-input v-model="ciServer" aria-label="QA 平台服务地址" placeholder="QA 后端或包含 API 代理的服务地址" />
      <pre class="ci-command">{{ ciCommand }}</pre>
      <p>默认要求全部通过。退出码 0 表示通过，1 表示质量门禁未通过，2 表示执行或配置异常。报告保存在 qa-artifacts。</p>
      <template #footer><el-button type="primary" @click="copyCiCommand">复制命令</el-button></template>
    </el-dialog>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { apiCaseOptions } from '@/api/case'
import { apiCreateSuite, apiDeleteSuite, apiRunSuite, apiUpdateSuite } from '@/api/task'

const props = defineProps({
  projectId: Number,
  suites: { type: Array, required: true },
  environmentId: Number,
  runDisabled: Boolean,
})
const emit = defineEmits(['changed', 'submitted'])
const visible = ref(false)
const ciSuite = ref(null)
const ciServer = ref(window.location.origin)
const ciCommand = computed(() => [
  'python server/run_regression.py',
  "--server-url '" + ciServer.value.replace(/'/g, "''") + "'",
  `--project-id ${props.projectId}`,
  `--suite-id ${ciSuite.value?.id || ''}`,
  props.environmentId ? `--environment-id ${props.environmentId}` : '',
].filter(Boolean).join(' '))

async function copyCiCommand() {
  try {
    await navigator.clipboard.writeText(ciCommand.value)
    ElMessage.success('CI 命令已复制')
  } catch { ElMessage.info('请从命令框中手动复制') }
}
const editingId = ref(null)
const name = ref('')
const caseIds = ref([])
const cases = ref([])
const loadingCases = ref(false)
const casesFailed = ref(false)
const saving = ref(false)
const runningId = ref(null)
let caseRequest = 0

const casesById = computed(() => new Map(cases.value.map(item => [item.id, item])))
const invalidCases = computed(() => !loadingCases.value && !casesFailed.value
  && caseIds.value.some(id => !casesById.value.get(id)?.enabled))

watch(() => props.projectId, () => {
  visible.value = false
  ciSuite.value = null
  caseRequest++
})

function caseLabel(id) {
  const item = casesById.value.get(id)
  if (!item) return `#${id} · 用例不可用`
  return `${item.method} · ${item.name}${item.enabled ? '' : '（已停用）'}`
}

async function loadCases() {
  const generation = ++caseRequest
  cases.value = []
  loadingCases.value = true
  casesFailed.value = false
  try {
    const rows = await apiCaseOptions(props.projectId)
    if (generation === caseRequest) cases.value = rows
  } catch {
    if (generation === caseRequest) casesFailed.value = true
  } finally {
    if (generation === caseRequest) loadingCases.value = false
  }
}

function openEditor(suite) {
  editingId.value = suite?.id ?? null
  name.value = suite?.name ?? ''
  caseIds.value = [...(suite?.case_ids || [])]
  visible.value = true
  loadCases()
}

function move(index, offset) {
  const target = index + offset
  const items = [...caseIds.value]
  const [selected] = items.splice(index, 1)
  items.splice(target, 0, selected)
  caseIds.value = items
}

async function save() {
  if (saving.value || loadingCases.value || casesFailed.value || invalidCases.value) return
  const project = props.projectId
  const payload = { name: name.value.trim(), case_ids: caseIds.value }
  if (!project || !payload.name || !payload.case_ids.length) return
  saving.value = true
  try {
    if (editingId.value) await apiUpdateSuite(project, editingId.value, payload)
    else await apiCreateSuite(project, payload)
    if (project === props.projectId) {
      visible.value = false
      emit('changed')
    }
    ElMessage.success('套件已保存')
  } catch { /* 请求层已提示 */ }
  finally { saving.value = false }
}

async function remove(suite) {
  const project = props.projectId
  try {
    await apiDeleteSuite(project, suite.id)
    if (project === props.projectId) emit('changed')
    ElMessage.success('套件已删除')
  } catch { /* 请求层已提示 */ }
}

async function run(suite) {
  if (runningId.value !== null || props.runDisabled) return
  const project = props.projectId
  runningId.value = suite.id
  try {
    await apiRunSuite(project, suite.id, props.environmentId)
    ElMessage.success('套件已提交')
  } catch { /* 请求层已提示，失败的派发也会生成批次记录 */ }
  finally {
    if (project === props.projectId) emit('submitted')
    runningId.value = null
  }
}
</script>

<style scoped>
.suite-panel { padding: 12px 16px 16px; background: white; border: 1px solid #e6e8ef; border-radius: 8px; }
header { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 8px; }
h3 { margin: 0; font-size: 15px; }
.el-select { width: 100%; }
.case-order { margin: 12px 0; padding-left: 24px; }
.case-order li { padding: 6px 0; border-bottom: 1px solid #eceff4; overflow-wrap: anywhere; }
.case-actions { display: flex; flex-wrap: wrap; }
.ci-command { padding: 12px; background: #f3f6fa; border-radius: 8px; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>

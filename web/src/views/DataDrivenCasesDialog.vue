<template>
  <el-dialog :model-value="true" :title="'数据驱动生成 · ' + projectName" width="min(980px, 96vw)"
    :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy" :before-close="requestClose">
    <p class="hint">使用当前编辑器的请求和断言作为模板，每次最多 100 组数据，每组生成一条停用草稿。展开预览可核对实际参数和预期。</p>
    <div class="template-summary">
      <strong>{{ activeTemplate.name }}</strong><code>{{ activeTemplate.method }} {{ activeTemplate.url }}</code>
      <el-tag v-if="isDirty" size="small" type="warning">有未保存修改</el-tag>
    </div>
    <el-collapse>
      <el-collapse-item title="复用模板与数据" name="datasets">
        <div class="actions">
          <el-select :model-value="datasetId" clearable placeholder="选择已保存的数据集" :disabled="busy" @change="loadDataset">
            <el-option v-for="item in datasets" :key="item.id" :value="item.id" :label="`${item.name} · ${item.row_count} 组`" />
          </el-select>
          <el-button :disabled="busy" @click="refreshDatasets">刷新列表</el-button>
          <el-button :disabled="busy" @click="useCurrentTemplate">使用当前编辑器模板</el-button>
        </div>
        <div class="actions">
          <el-input v-model="datasetName" placeholder="数据集名称" maxlength="80" :disabled="busy" aria-label="数据集名称" />
          <el-button :disabled="busy || !datasetName.trim() || !document.trim()" @click="saveDataset(true)">另存为新数据集</el-button>
          <el-button :disabled="busy || !savedDataset || !datasetName.trim()" @click="saveDataset(false)">保存更新</el-button>
          <el-button type="danger" plain :disabled="busy || !savedDataset" @click="deleteDataset">删除数据集</el-button>
        </div>
        <p class="hint">载入时恢复保存的请求模板与数据。保存更新会增加版本号，生成的用例仍可独立维护。</p>
      </el-collapse-item>
    </el-collapse>
    <p class="hint">数据行包含 name 和 variables。variables 里填写本次要替换的变量，环境变量可省略。JSON 正文中的完整占位符会保留数据类型。</p>
    <div class="actions">
      <el-button :disabled="busy" @click="fillExample">填入数据模板</el-button>
      <label class="file-control">
        <span>选择 JSON 文件</span>
        <input type="file" accept=".json,application/json" :disabled="busy" @change="readFile" />
      </label>
    </div>
    <el-input v-model="document" type="textarea" :rows="9" aria-label="测试数据 JSON"
      :placeholder="example" :disabled="busy" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <div class="actions">
      <el-button :loading="previewing" :disabled="busy || !document.trim()" @click="preview">预览生成结果</el-button>
      <template v-if="cases.length">
        <span>共 {{ cases.length }} 条，已选 {{ selected.length }} 条</span>
        <el-button :disabled="busy" @click="selectNew">选择全部新草稿</el-button>
        <el-button :disabled="busy || !selected.length" @click="selected = []">清空选择</el-button>
      </template>
    </div>
    <el-table v-if="cases.length" :data="cases" row-key="index" size="small" max-height="380">
      <el-table-column type="expand">
        <template #default="{ row }">
          <div class="request-details">
            <section><h3>请求头</h3><pre>{{ pretty(row.case.headers) }}</pre></section>
            <section><h3>查询参数</h3><pre>{{ pretty(row.case.params) }}</pre></section>
            <section><h3>请求正文</h3><pre>{{ row.case.body || '空' }}</pre></section>
            <section><h3>断言与提取规则</h3><pre>{{ pretty(row.case.assertions) }}</pre></section>
          </div>
        </template>
      </el-table-column>
      <el-table-column width="45">
        <template #default="{ row }">
          <el-checkbox :model-value="selected.includes(row.index)" :disabled="busy || row.exists"
            :aria-label="'选择 ' + row.case.name" @change="checked => toggle(row.index, checked)" />
        </template>
      </el-table-column>
      <el-table-column prop="case.name" label="场景" min-width="170" />
      <el-table-column label="请求" min-width="200">
        <template #default="{ row }"><code>{{ row.case.method }} {{ row.case.url }}</code></template>
      </el-table-column>
      <el-table-column label="检查" min-width="180">
        <template #default="{ row }">
          <el-tag v-if="row.exists" type="info" size="small">相同草稿已存在</el-tag>
          <span v-else-if="row.remaining_variables.length" class="hint">执行时仍需提供 {{ row.remaining_variables.join('、') }}</span>
          <span v-else>可生成</span>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <el-button :disabled="busy" @click="requestClose">关闭</el-button>
      <el-button type="primary" :loading="importing" :disabled="busy || !selected.length" @click="createCases">
        生成 {{ selected.length }} 条草稿
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiImportDataCases, apiPreviewDataCases, apiDatasets, apiDataset,
  apiCreateDataset, apiUpdateDataset, apiDeleteDataset } from '@/api/case'

const props = defineProps({
  projectId: { type: Number, required: true },
  projectName: { type: String, required: true },
  template: { type: Object, required: true },
})
const emit = defineEmits(['close', 'imported'])
const document = ref('')
const activeTemplate = ref(JSON.parse(JSON.stringify(props.template)))
const datasets = ref([])
const datasetId = ref(null)
const savedDataset = ref(null)
const datasetName = ref('')
const datasetBusy = ref(false)
const cases = ref([])
const selected = ref([])
const error = ref('')
const reading = ref(false)
const previewing = ref(false)
const importing = ref(false)
const busy = computed(() => reading.value || previewing.value || importing.value || datasetBusy.value)
const draftSnapshot = computed(() => JSON.stringify([activeTemplate.value, document.value, datasetName.value]))
const savedSnapshot = ref(draftSnapshot.value)
const isDirty = computed(() => draftSnapshot.value !== savedSnapshot.value)
const example = computed(() => {
  const fields = { ...activeTemplate.value }
  delete fields.name
  const variables = Object.fromEntries(
    [...new Set([...JSON.stringify(fields).matchAll(/\{\{([^{}]+)\}\}/g)].map(match => match[1]))]
      .map(name => [name, '请填写']),
  )
  return pretty([{ name: '正常场景', variables }, { name: '边界场景', variables }])
})

watch([document, activeTemplate], () => { cases.value = []; selected.value = []; error.value = '' }, { flush: 'sync' })

async function confirmDiscard() {
  if (!isDirty.value) return true
  datasetBusy.value = true
  try {
    await ElMessageBox.confirm('当前模板或测试数据有未保存的修改，确定放弃这些修改？', '未保存的修改', {
      type: 'warning', confirmButtonText: '放弃修改', cancelButtonText: '继续编辑',
    })
    return true
  } catch { return false }
  finally { datasetBusy.value = false }
}

async function requestClose() {
  if (!busy.value && await confirmDiscard()) emit('close')
}

function useCurrentTemplate() {
  activeTemplate.value = JSON.parse(JSON.stringify(props.template))
}

async function refreshDatasets() {
  datasetBusy.value = true
  try { datasets.value = await apiDatasets(props.projectId) }
  catch { error.value = '数据集列表刷新失败，请点击刷新列表重试。' }
  finally { datasetBusy.value = false }
}

async function loadDataset(id) {
  if (busy.value || id === datasetId.value || !await confirmDiscard()) return
  if (!id) {
    datasetId.value = null
    savedDataset.value = null
    datasetName.value = ''
    useCurrentTemplate()
    return
  }
  datasetBusy.value = true
  try {
    const data = await apiDataset(props.projectId, id)
    datasetId.value = data.id
    savedDataset.value = data
    datasetName.value = data.name
    activeTemplate.value = data.template
    document.value = data.rows
    savedSnapshot.value = draftSnapshot.value
  } catch (err) {
    datasetId.value = savedDataset.value?.id || null
    error.value = err.response?.data?.message || err.message
  } finally { datasetBusy.value = false }
}

async function saveDataset(asNew) {
  if (busy.value) return
  datasetBusy.value = true
  error.value = ''
  try {
    const data = { ...payload(), name: datasetName.value.trim() }
    const saved = asNew
      ? await apiCreateDataset(props.projectId, data)
      : await apiUpdateDataset(props.projectId, savedDataset.value.id, { ...data, revision: savedDataset.value.revision })
    savedDataset.value = saved
    datasetId.value = saved.id
    datasetName.value = saved.name
    savedSnapshot.value = draftSnapshot.value
    ElMessage.success(`数据集已保存，版本 ${saved.revision}`)
    await refreshDatasets()
  } catch (err) { error.value = err.response?.data?.message || err.message }
  finally { datasetBusy.value = false }
}

async function deleteDataset() {
  if (busy.value || !savedDataset.value) return
  datasetBusy.value = true
  error.value = ''
  try {
    await ElMessageBox.confirm(`删除数据集「${savedDataset.value.name}」？`, '删除数据集', { type: 'warning' })
    await apiDeleteDataset(props.projectId, savedDataset.value.id, savedDataset.value.revision)
    savedDataset.value = null
    datasetId.value = null
    datasetName.value = ''
    ElMessage.success('数据集已删除')
    await refreshDatasets()
  } catch (err) {
    if (err !== 'cancel' && err !== 'close') error.value = err.response?.data?.message || err.message
  } finally { datasetBusy.value = false }
}

function pretty(value) {
  return JSON.stringify(value, null, 2)
}

async function fillExample() {
  if (busy.value || (document.value && !await confirmDiscard())) return
  document.value = example.value
}

async function readFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value) return
  if (file.size > 1024 * 1024) {
    error.value = '测试数据文件不能超过 1 MiB'
    return
  }
  if (document.value && !await confirmDiscard()) return
  reading.value = true
  try { document.value = await file.text() }
  catch { error.value = '无法读取文件，请重新选择' }
  finally { reading.value = false }
}

function payload() {
  const source = document.value.replace(/^\uFEFF/, '')
  const rows = JSON.parse(source)
  if (!Array.isArray(rows) || !rows.length || rows.length > 100) {
    throw new Error('测试数据应为包含 1 到 100 个场景的 JSON 数组')
  }
  // Send the original JSON text so JavaScript number rounding cannot change test data.
  return { template: activeTemplate.value, rows: source }
}

function selectNew() {
  selected.value = cases.value.filter(row => !row.exists).map(row => row.index)
}

function toggle(index, checked) {
  selected.value = checked ? [...new Set([...selected.value, index])] : selected.value.filter(value => value !== index)
}

async function preview() {
  if (busy.value) return
  error.value = ''
  cases.value = []
  selected.value = []
  previewing.value = true
  try {
    const result = await apiPreviewDataCases(props.projectId, payload())
    cases.value = result.cases
    selectNew()
  } catch (err) {
    error.value = err.response?.data?.message || err.message
  } finally { previewing.value = false }
}

async function createCases() {
  if (busy.value || !selected.value.length) return
  importing.value = true
  error.value = ''
  try {
    const result = await apiImportDataCases(props.projectId, { ...payload(), selected: selected.value })
    ElMessage.success(`已生成 ${result.created} 条停用草稿，跳过 ${result.skipped_existing} 条相同用例`)
    emit('imported')
  } catch (err) {
    error.value = err.response?.data?.message || err.message
  } finally { importing.value = false }
}

onMounted(refreshDatasets)
</script>

<style scoped>
.hint { color: #53647a; line-height: 1.6; overflow-wrap: anywhere; }
.template-summary { display: flex; flex-wrap: wrap; gap: 8px 16px; padding: 12px; background: #f3f6fa; border-radius: 8px; }
.actions, .file-control { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.actions { margin: 12px 0; }
.actions .el-button { margin-left: 0; }
.actions .el-select, .actions .el-input { width: min(100%, 260px); }
.file-control input { max-width: 220px; }
.el-alert { margin-top: 12px; }
.request-details { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 12px; padding: 8px 20px; }
h3 { margin: 0 0 8px; font-size: 13px; }
pre { margin: 0; max-height: 220px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
code { overflow-wrap: anywhere; }
</style>

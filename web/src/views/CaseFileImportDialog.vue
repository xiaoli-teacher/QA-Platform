<template>
  <el-dialog :model-value="true" :title="'用例文件导入 · ' + projectName" width="min(940px, 96vw)"
    :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy" @close="$emit('close')">
    <el-alert title="无需 AI。新增或更新后均停用，核对请求、认证和断言再启用；不会执行文件中的请求。"
      type="info" :closable="false" />
    <div class="file-actions">
      <input type="file" accept=".json,.csv,.md,text/csv,application/json,text/markdown" aria-label="选择用例文件"
        :disabled="busy" @change="readFile" />
      <el-button :disabled="busy" @click="downloadTemplate">下载 CSV 模板</el-button>
    </div>
    <div class="file-actions">
      <el-select v-model="kind" aria-label="文件格式" :disabled="busy" style="width: 150px">
        <el-option label="JSON" value="json" /><el-option label="CSV" value="csv" /><el-option label="Markdown" value="markdown" />
      </el-select>
      <el-checkbox v-model="update" :disabled="busy">按导出文件的 ID 和校验值更新现有用例</el-checkbox>
    </div>
    <p class="hint">修改已有用例：先在「批量管理 → 选择用例」导出 JSON，编辑后选择更新。CSV 使用模板英文字段，headers、params、assertions 填 JSON。</p>
    <p v-if="kind === 'markdown'" class="hint">Markdown 支持一个 JSON 代码块或平台导出的文字测试点。文字测试点只识别名称、接口和明确状态码，前置、请求体、Cookie 与多步操作需人工补全。</p>
    <el-input v-model="document" type="textarea" :rows="8" aria-label="用例文件内容" :disabled="busy"
      placeholder='粘贴 JSON 数组或 {"format":"qa-platform-cases/v1","cases":[...]}，也可上传文件后编辑' />
    <el-button class="preview" :loading="previewing" :disabled="busy || !document.trim()" @click="preview">预览用例</el-button>
    <el-alert v-for="notice in notices" :key="notice" :title="notice" type="warning" :closable="false" />
    <template v-if="rows.length">
      <div class="file-actions">
        <span>{{ rows.length }} 条 · 已选 {{ selected.length }} 条</span>
        <el-button :disabled="busy" @click="selected = rows.filter(eligible).map(row => row.index)">勾选可导入项</el-button>
        <el-button :disabled="busy" @click="selected = []">清空选择</el-button>
      </div>
      <el-table :data="rows" size="small" max-height="330">
        <el-table-column width="45"><template #default="{ row }">
          <el-checkbox :model-value="selected.includes(row.index)" :aria-label="`导入 ${row.case.name}`"
            :disabled="busy || !eligible(row)" @change="checked => toggle(row.index, checked)" />
        </template></el-table-column>
        <el-table-column label="用例" min-width="250"><template #default="{ row }">
          <div>{{ row.case.name }}</div><code>{{ row.case.method }} {{ row.case.url }}</code>
        </template></el-table-column>
        <el-table-column label="检查" min-width="220"><template #default="{ row }">
          <el-tag size="small">{{ update ? `更新 #${row.id}` : row.exists ? '配置已存在，跳过' : '新增草稿' }}</el-tag>
          <div v-for="warning in row.warnings" :key="warning" class="hint">{{ warning }}</div>
        </template></el-table-column>
      </el-table>
    </template>
    <template #footer>
      <el-button :disabled="busy" @click="$emit('close')">关闭</el-button>
      <el-button type="primary" :loading="importing" :disabled="busy || !selected.length" @click="apply">
        {{ update ? '更新并停用' : '导入草稿' }} {{ selected.length }} 条
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiImportCaseFile, apiPreviewCaseFile } from '@/api/case'

const props = defineProps({ projectId: { type: Number, required: true }, projectName: String })
const emit = defineEmits(['close', 'imported'])
const document = ref('')
const kind = ref('json')
const update = ref(false)
const rows = ref([])
const selected = ref([])
const notices = ref([])
const reading = ref(false)
const previewing = ref(false)
const importing = ref(false)
const busy = computed(() => reading.value || previewing.value || importing.value)
const payload = () => ({ document: document.value, kind: kind.value, mode: update.value ? 'update' : 'create' })
const eligible = row => update.value || !row.exists
watch([document, kind, update], () => { rows.value = []; selected.value = []; notices.value = [] }, { flush: 'sync' })

async function readFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value) return
  if (file.size > 1024 * 1024) return ElMessage.warning('文件不能超过 1 MiB')
  reading.value = true
  try {
    kind.value = file.name.toLowerCase().endsWith('.csv') ? 'csv' : file.name.toLowerCase().endsWith('.md') ? 'markdown' : 'json'
    document.value = await file.text()
  } catch { ElMessage.error('文件读取失败，请重选 UTF-8 文件') }
  finally { reading.value = false }
}
async function preview() {
  if (busy.value) return
  previewing.value = true
  rows.value = []; selected.value = []; notices.value = []
  try {
    const result = await apiPreviewCaseFile(props.projectId, payload())
    rows.value = result.cases; notices.value = result.notices
  } catch { /* 请求层提示 */ }
  finally { previewing.value = false }
}
function toggle(index, checked) {
  selected.value = checked ? [...new Set([...selected.value, index])] : selected.value.filter(i => i !== index)
}
async function apply() {
  if (busy.value || !selected.value.length) return
  importing.value = true
  try {
    if (update.value) await ElMessageBox.confirm(`更新 ${selected.value.length} 条现有用例并停用，历史报告保留。是否继续？`, '确认更新', { type: 'warning' })
    const result = await apiImportCaseFile(props.projectId, { ...payload(), selected: selected.value })
    ElMessage.success(`新增 ${result.created} 条，更新 ${result.updated} 条，跳过 ${result.skipped_existing} 条重复配置`)
    emit('imported')
  } catch { /* 取消或请求层提示；保留输入 */ }
  finally { importing.value = false }
}
function downloadTemplate() {
  const data = [ ['name', 'method', 'url', 'headers', 'params', 'body_type', 'body', 'assertions'],
    ['健康检查示例（按实际接口修改）', 'GET', '/health', '{}', '{}', 'none', '', '[{"type":"status_code","op":"eq","value":200}]'] ]
  const csv = '\ufeff' + data.map(row => row.map(value => `"${value.replaceAll('"', '""')}"`).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const link = window.document.createElement('a')
  link.href = url; link.download = 'test-cases-template.csv'; link.click(); URL.revokeObjectURL(url)
}
</script>
<style scoped>
.file-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin: 14px 0; }
.hint { color: #657387; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.preview { margin: 14px 0; }
code { overflow-wrap: anywhere; }
</style>

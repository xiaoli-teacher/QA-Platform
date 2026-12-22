<template>
  <el-dialog :model-value="true" :title="'OpenAPI 导入 · ' + projectName" width="min(920px, 96vw)"
    :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy" @close="$emit('close')">
    <p class="hint">上传或粘贴 OpenAPI 3.x JSON。草稿使用项目或执行环境的 Base URL，核对变量、请求体和断言后再启用。</p>
    <label class="file-control">
      <span>选择 JSON 文件</span>
      <input type="file" accept=".json,application/json" :disabled="busy" @change="readFile" />
    </label>
    <el-input v-model="document" type="textarea" :rows="5" placeholder="或粘贴 OpenAPI JSON"
      aria-label="OpenAPI JSON" :disabled="busy" />
    <div class="actions">
      <el-button :loading="previewing" :disabled="reading || importing || !document.trim()" @click="preview">
        预览接口
      </el-button>
      <span v-if="operations.length">{{ operations.length }} 个接口 · 已选 {{ selected.length }} 个</span>
    </div>

    <template v-if="operations.length">
      <el-alert v-for="notice in notices" :key="notice" :title="notice" type="warning" :closable="false" />
      <div class="actions">
        <el-input v-model="keyword" clearable placeholder="筛选方法、路径或标题" aria-label="筛选接口" />
        <el-button :disabled="importing || !visibleOperations.some(row => !row.exists)" @click="selectVisible">
          勾选当前列表
        </el-button>
        <el-button :disabled="importing || !selected.length" @click="selected = []">清空选择</el-button>
      </div>
      <el-table :data="visibleOperations" row-key="key" size="small" max-height="360">
        <el-table-column width="48">
          <template #default="{ row }">
            <el-checkbox :model-value="selected.includes(row.key)" :disabled="row.exists || importing"
              :aria-label="row.method + ' ' + row.path" @change="(checked) => toggle(row.key, checked)" />
          </template>
        </el-table-column>
        <el-table-column label="接口" min-width="230">
          <template #default="{ row }">
            <div><code>{{ row.method }} {{ row.path }}</code></div>
            <div class="hint">{{ row.name }}</div>
          </template>
        </el-table-column>
        <el-table-column label="预期 HTTP" width="104">
          <template #default="{ row }">{{ row.expected || '需补充' }}</template>
        </el-table-column>
        <el-table-column label="导入检查" min-width="235">
          <template #default="{ row }">
            <el-tag v-if="row.exists" size="small" type="info">已存在</el-tag>
            <div v-else-if="row.variables.length || row.notes.length">
              <div v-if="row.variables.length" class="hint">需配置变量：{{ row.variables.join('、') }}</div>
              <div v-for="note in row.notes" :key="note" class="hint">{{ note }}</div>
            </div>
            <span v-else>可导入</span>
          </template>
        </el-table-column>
      </el-table>
    </template>

    <template #footer>
      <el-button :disabled="busy" @click="$emit('close')">关闭</el-button>
      <el-button type="primary" :loading="importing" :disabled="busy || !selected.length" @click="applyImport">
        导入 {{ selected.length }} 个草稿
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { apiImportOpenApi, apiPreviewOpenApi } from '@/api/case'

const props = defineProps({
  projectId: { type: Number, required: true },
  projectName: { type: String, required: true },
})
const emit = defineEmits(['close', 'imported'])
const document = ref('')
const keyword = ref('')
const operations = ref([])
const selected = ref([])
const notices = ref([])
const reading = ref(false)
const previewing = ref(false)
const importing = ref(false)
const busy = computed(() => reading.value || previewing.value || importing.value)
const visibleOperations = computed(() => {
  const search = keyword.value.trim().toLowerCase()
  return operations.value.filter(row => `${row.method} ${row.path} ${row.name}`.toLowerCase().includes(search))
})

watch(document, clearPreview, { flush: 'sync' })

function clearPreview() {
  operations.value = []
  selected.value = []
  notices.value = []
}

async function readFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value) return
  if (file.size > 1024 * 1024) {
    ElMessage.warning('JSON 文件不能超过 1 MiB')
    return
  }
  reading.value = true
  try { document.value = await file.text() }
  catch { ElMessage.error('无法读取文件，请重新选择') }
  finally { reading.value = false }
}

async function preview() {
  if (busy.value) return
  previewing.value = true
  clearPreview()
  try {
    const result = await apiPreviewOpenApi(props.projectId, document.value)
    operations.value = result.operations
    notices.value = result.notices
    keyword.value = ''
  } catch { /* 请求层已提示 */ }
  finally { previewing.value = false }
}

function selectVisible() {
  const keys = visibleOperations.value.filter(row => !row.exists).map(row => row.key)
  selected.value = [...new Set([...selected.value, ...keys])]
}

function toggle(key, checked) {
  selected.value = checked ? [...new Set([...selected.value, key])] : selected.value.filter(value => value !== key)
}

async function applyImport() {
  if (busy.value || !selected.value.length) return
  importing.value = true
  try {
    const result = await apiImportOpenApi(props.projectId, {
      document: document.value, selected: selected.value,
    })
    ElMessage.success(`已导入 ${result.created} 个草稿，跳过 ${result.skipped_existing} 个已有接口`)
    emit('imported')
  } catch { /* 请求层已提示 */ }
  finally { importing.value = false }
}
</script>

<style scoped>
.hint { color: #53647a; overflow-wrap: anywhere; }
.file-control, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 10px 0; }
.file-control input { max-width: 100%; }
.actions .el-input { width: min(100%, 270px); }
.actions .el-button { margin-left: 0; }
.el-alert { margin-bottom: 8px; }
</style>

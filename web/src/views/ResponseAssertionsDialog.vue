<template>
  <el-dialog :model-value="true" title="从响应生成断言" width="min(840px, 96vw)"
    :close-on-click-modal="false" @update:model-value="open => !open && emit('close')">
    <div class="response-assertions">
      <el-input v-model="keyword" clearable placeholder="搜索 JSON 路径或响应头" aria-label="搜索断言候选" />
      <el-table :data="visibleCandidates" row-key="key" size="small" max-height="400" empty-text="没有匹配的断言候选">
        <el-table-column prop="label" label="响应字段" min-width="190" show-overflow-tooltip />
        <el-table-column prop="display" label="观察值" min-width="170" show-overflow-tooltip />
        <el-table-column label="添加方式" width="245">
          <template #default="{ row }">
            <el-button v-if="row.value !== undefined" size="small"
              :type="selected.get(row.key) === 'eq' ? 'primary' : 'default'"
              :aria-pressed="selected.get(row.key) === 'eq'" :aria-label="`${row.label} 等于观察值`"
              @click="toggle(row.key, 'eq')">等于观察值</el-button>
            <el-button v-if="row.exists" size="small"
              :type="selected.get(row.key) === 'exists' ? 'primary' : 'default'"
              :aria-pressed="selected.get(row.key) === 'exists'" :aria-label="`${row.label} 存在且非 null`"
              @click="toggle(row.key, 'exists')">存在</el-button>
            <el-button v-if="row.canExtract" size="small"
              :type="extractNames.has(row.key) ? 'primary' : 'default'"
              :aria-pressed="extractNames.has(row.key)" :aria-label="`${row.label} 提取变量`"
              @click="toggleExtraction(row.key)">提取变量</el-button>
          </template>
        </el-table-column>
      </el-table>
      <p v-if="matching.length > visibleCandidates.length" class="match-limit">
        显示前 {{ visibleCandidates.length }} 个匹配项，共 {{ matching.length }} 个。可以缩小搜索范围。
      </p>
      <div v-if="extractionCandidates.length" class="extraction-form">
        <p class="match-limit">设置变量名，后续用例可用双花括号引用它。</p>
        <div v-for="row in extractionCandidates" :key="row.key" class="extraction-row">
          <code>{{ row.path }}</code>
          <el-input :model-value="extractNames.get(row.key)" size="small" placeholder="变量名"
            :aria-label="`${row.label} 的变量名`" @update:model-value="name => extractNames.set(row.key, name)" />
          <el-button link type="danger" :aria-label="`移除 ${row.label} 的提取`"
            @click="extractNames.delete(row.key)">移除</el-button>
        </div>
        <el-alert v-if="variableError" type="warning" :title="variableError" :closable="false" />
      </div>
    </div>
    <template #footer>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :disabled="!selectedCount || Boolean(variableError)" @click="apply">
        添加 {{ selectedCount }} 条规则
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { assertionCandidates, extractionNameError, makeResponseAssertion, makeResponseExtraction } from '@/utils/responseAssertions'

const props = defineProps({
  result: { type: Object, required: true },
  assertions: { type: Array, required: true },
})
const emit = defineEmits(['close', 'apply'])
const keyword = ref('')
const selected = ref(new Map())
const extractNames = ref(new Map())
const candidates = computed(() => assertionCandidates(props.result))
const matching = computed(() => {
  const search = keyword.value.trim().toLowerCase()
  return candidates.value.filter(row => row.label.toLowerCase().includes(search))
})
const visibleCandidates = computed(() => matching.value.slice(0, 80))
const extractionCandidates = computed(() => candidates.value.filter(row => extractNames.value.has(row.key)))
const extractions = computed(() => extractionCandidates.value.map(row => makeResponseExtraction(row, extractNames.value.get(row.key))))
const variableError = computed(() => extractionNameError(props.assertions, extractions.value))
const selectedCount = computed(() => selected.value.size + extractions.value.length)

function toggle(key, op) {
  if (selected.value.get(key) === op) selected.value.delete(key)
  else selected.value.set(key, op)
}

function toggleExtraction(key) {
  if (extractNames.value.has(key)) extractNames.value.delete(key)
  else extractNames.value.set(key, '')
}

function apply() {
  if (!selectedCount.value || variableError.value) return
  const assertions = candidates.value.filter(row => selected.value.has(row.key))
    .map(row => makeResponseAssertion(row, selected.value.get(row.key)))
  emit('apply', [...assertions, ...extractions.value])
}
</script>

<style scoped>
.response-assertions { display: grid; gap: 10px; }
.response-assertions :deep(.el-table .el-button) { margin: 2px 4px 2px 0; }
.match-limit { margin: 0; color: #606266; font-size: 12px; }
.extraction-form { display: grid; gap: 8px; }
.extraction-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.extraction-row code { min-width: 0; flex: 1 1 180px; overflow-wrap: anywhere; }
.extraction-row .el-input { width: min(100%, 190px); }
</style>

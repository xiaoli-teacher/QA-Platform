<template>
  <el-dialog :model-value="true" :title="`批次对比 · #${runId}`" width="min(920px, 96vw)"
    @update:model-value="value => !value && emit('close')">
    <div v-loading="loadingBaselines" class="comparison">
      <el-alert v-if="baselineError" title="无法加载基准批次" type="error" :closable="false">
        <el-button link type="primary" @click="loadBaselines">重试</el-button>
      </el-alert>
      <el-empty v-else-if="!loadingBaselines && !baselines.length"
        description="当前项目没有可对比的较早批次" :image-size="70" />
      <template v-else-if="baselines.length">
        <label class="baseline-picker">
          基准批次
          <el-select v-model="baselineId" filterable placeholder="选择基准批次" @change="loadComparison">
            <el-option v-for="batch in baselines" :key="batch.id" :value="batch.id"
              :label="`#${batch.id} · ${batch.name} · ${batch.created_at}`" />
          </el-select>
        </label>
        <div v-loading="loadingComparison" class="comparison-result">
          <el-alert v-if="comparisonError" title="无法对比这两个批次" type="error" :closable="false">
            <el-button link type="primary" @click="loadComparison">重试</el-button>
          </el-alert>
          <template v-if="comparison">
            <div class="batch-context">
              <div v-for="side in sides" :key="side.key">
                <strong>{{ side.label }} #{{ comparison[side.key].id }}</strong>
                <span>{{ environmentLabel(comparison[side.key].environment) }}</span>
                <span>已记录 {{ comparison[side.key].done }} / {{ comparison[side.key].total }} 条结果</span>
                <router-link :to="{ path: '/tasks', query: { run_id: comparison[side.key].id } }">查看详情</router-link>
              </div>
            </div>
            <el-alert v-if="comparison.environment_relation === 'different'"
              title="两个批次的执行环境快照不同，请结合环境差异判断状态变化。"
              type="warning" :closable="false" show-icon />
            <el-alert v-else-if="comparison.environment_relation === 'unknown'"
              title="历史批次缺少执行环境快照，无法核对目标环境。"
              type="info" :closable="false" show-icon />
            <p v-if="unmatchedResults" class="paired-note">
              有 {{ unmatchedResults }} 条历史结果缺少唯一用例 ID 或有效状态，未纳入对比。
            </p>
            <el-radio-group v-model="filter" size="small" class="change-filters" aria-label="用例变化筛选">
              <el-radio-button v-for="[key, label] in changeGroups" :key="key" :value="key">
                {{ label }} {{ comparison.counts[key] }}
              </el-radio-button>
            </el-radio-group>
            <el-table :data="visibleCases" size="small" max-height="420" row-key="case_id"
              empty-text="这一组没有用例">
              <el-table-column prop="case_name" label="用例" min-width="150" show-overflow-tooltip />
              <el-table-column v-for="side in sides" :key="side.key" :label="side.label" min-width="132">
                <template #default="{ row }">
                  <el-tag :type="statusType(row[side.key].status)" size="small">{{ statusLabel(row[side.key]) }}</el-tag>
                  <span v-if="row[side.key].status_code != null" class="http-code">HTTP {{ row[side.key].status_code }}</span>
                </template>
              </el-table-column>
            </el-table>
          </template>
        </div>
      </template>
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { apiBatchComparison, apiComparisonBaselines } from '@/api/stats'

const props = defineProps({ runId: { type: Number, required: true } })
const emit = defineEmits(['close'])
const sides = [{ key: 'baseline', label: '基准批次' }, { key: 'current', label: '当前批次' }]
const changeGroups = [
  ['regression', '新增失败'], ['recovered', '已恢复'], ['still_failing', '仍未通过'],
  ['one_sided', '单侧有结果'], ['still_passing', '持续通过'],
]
const baselines = ref([])
const baselineId = ref()
const loadingBaselines = ref(false)
const baselineError = ref(false)
const comparison = ref(null)
const loadingComparison = ref(false)
const comparisonError = ref(false)
const filter = ref('regression')
let comparisonRequest = 0

const visibleCases = computed(() => comparison.value?.cases.filter(row => row.change === filter.value) || [])
const unmatchedResults = computed(() => {
  const counts = comparison.value?.unmatched_results
  return counts ? counts.baseline + counts.current : 0
})
const statusType = (status) => ({ success: 'success', failed: 'danger', error: 'warning' }[status] || 'info')
const statusLabel = (step) => ({
  assertion: '断言失败', missing_assertion: '无断言', timeout: '请求超时',
  configuration: '配置错误', request: '请求异常',
}[step.error_kind] || {
  success: '通过', failed: '失败', error: '异常', not_in_scope: '未列入计划', no_result: '无结果',
}[step.status])
const environmentLabel = (environment) => environment
  ? [environment.name, environment.base_url].filter(Boolean).join(' · ')
  : '无环境快照'

async function loadBaselines() {
  loadingBaselines.value = true
  baselineError.value = false
  try {
    const { items, source_batch_id: sourceId } = await apiComparisonBaselines(props.runId)
    baselines.value = items
    baselineId.value = items.find(item => item.id === sourceId)?.id ?? items[0]?.id
  } catch {
    baselineError.value = true
  } finally {
    loadingBaselines.value = false
  }
  if (baselineId.value) await loadComparison()
}

async function loadComparison() {
  const generation = ++comparisonRequest
  loadingComparison.value = true
  comparisonError.value = false
  comparison.value = null
  try {
    const data = await apiBatchComparison(props.runId, baselineId.value)
    if (generation === comparisonRequest) {
      comparison.value = data
      filter.value = changeGroups.find(([key]) => data.counts[key] > 0)?.[0] || 'regression'
    }
  } catch {
    if (generation === comparisonRequest) comparisonError.value = true
  } finally {
    if (generation === comparisonRequest) loadingComparison.value = false
  }
}

onMounted(loadBaselines)
</script>

<style scoped>
.comparison, .comparison-result { display: grid; gap: 12px; min-height: 64px; }
.baseline-picker { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.baseline-picker .el-select { flex: 1; min-width: min(100%, 320px); }
.batch-context {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr));
  gap: 10px;
}
.batch-context div {
  display: grid;
  gap: 5px;
  overflow-wrap: anywhere;
  border: 1px solid #e6e8ef;
  border-radius: 8px;
  padding: 10px 12px;
}
.batch-context a { color: var(--el-color-primary); justify-self: start; }
.paired-note { color: #606266; margin: 0; font-size: 13px; }
.change-filters { gap: 6px; }
.change-filters :deep(.el-radio-button__inner) {
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
}
.http-code { margin-left: 6px; white-space: nowrap; font-size: 11px; }
</style>

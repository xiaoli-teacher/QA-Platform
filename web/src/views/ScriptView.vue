<template>
  <div class="script-page">
    <el-alert v-if="!userStore.isAdmin" title="代码执行仅向管理员开放；你可以管理自己项目中的脚本草稿。" type="info" :closable="false" />
    <!-- 顶部：项目选择 + 新建 -->
    <div class="toolbar panel">
      <el-select v-model="projectId" placeholder="请选择项目" clearable style="width: 220px" :disabled="busy" @change="onProjectChange">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
      <el-button size="small" type="primary" plain :icon="Plus" :disabled="!projectId || busy" @click="createScript">
        新建脚本
      </el-button>
      <span class="tip">Python 片段：数据准备、复杂断言、多步流程；platform 对象可发请求 / 读环境变量</span>
    </div>

    <el-row :gutter="16" v-if="projectId">
      <!-- 左：脚本列表 -->
      <el-col :span="7">
        <el-card shadow="never" class="list-card">
          <template #header>脚本列表</template>
          <div
            v-for="s in scripts"
            :key="s.id"
            class="script-item"
            :class="{ active: currentId === s.id }"
            @click="selectScript(s.id)"
          >
            <div class="s-line">
              <span class="s-name">{{ s.name }}</span>
            </div>
            <div class="s-meta">{{ s.updated_at }}</div>
          </div>
          <el-empty v-if="!scripts.length" description="还没有脚本，点击右上角新建" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 右：编辑器 + 输出 -->
      <el-col :span="17">
        <el-card shadow="never" class="editor-card" v-loading="opening">
          <template #header>
            <div class="card-head">
              <span>{{ current ? `编辑脚本 · ${current.name}` : '编辑脚本' }}</span>
              <div>
                <el-button link type="danger" :disabled="!currentId || busy" @click="removeScript">删除</el-button>
                <el-button link type="primary" :disabled="!currentId" @click="showHistory">执行历史</el-button>
                <el-button size="small" :loading="saving" :disabled="!currentId || busy" @click="save(false)">保存</el-button>
                <el-button size="small" type="primary" :loading="running" :disabled="!currentId || busy || !userStore.isAdmin" @click="saveAndRun">
                  保存并运行
                </el-button>
              </div>
            </div>
          </template>

          <div v-if="current" class="editor-body">
            <div class="meta-line">
              <el-input v-model="current.name" size="small" style="width: 200px" placeholder="脚本名" :disabled="busy" />
              <el-input v-model="current.description" size="small" style="flex: 1" placeholder="描述（可选）" :disabled="busy" />
            </div>
            <el-input
              v-model="current.code"
              type="textarea"
              :rows="16"
              class="code-input mono"
              :disabled="busy"
              spellcheck="false"
              placeholder="# Python 代码，platform.http / platform.var 可用"
            />
            <div class="code-help mono">
              platform.http(url, method, headers, params, json) → {status_code, json, text} ·
              platform.var('变量名') · platform.log(...) · RESULT = 结果
            </div>
          </div>
          <el-empty v-else description="从左侧选择一个脚本开始编辑" :image-size="80" />
        </el-card>

        <!-- 输出面板 -->
        <el-card v-if="output" shadow="never" class="output-card">
          <template #header>
            <div class="card-head">
              <div class="out-head">
                <el-tag size="small" :type="outType(output.status)">{{ outLabel(output.status) }}</el-tag>
                <span class="mono muted">#{{ output.run_id }} · {{ output.duration_ms }} ms · {{ output.created_at }}</span>
              </div>
            </div>
          </template>
          <div v-if="output.error" class="out-error mono">{{ output.error }}</div>
          <div v-if="output.output" class="out-block">
            <div class="out-label">控制台输出</div>
            <pre class="mono out-pre">{{ output.output }}</pre>
          </div>
          <div v-if="output.result !== null && output.result !== undefined" class="out-block">
            <div class="out-label">RESULT</div>
            <pre class="mono out-pre ok">{{ prettyResult }}</pre>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-empty v-if="!projectId" description="请选择项目后查看脚本" :image-size="100" />

    <!-- 执行历史弹窗 -->
    <el-dialog v-model="historyVisible" title="执行历史" width="720px">
      <el-table :data="history" size="small" max-height="420">
        <el-table-column prop="id" label="#" width="60" />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="outType(row.status)">{{ outLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="duration_ms" label="耗时" width="90">
          <template #default="{ row }">{{ row.duration_ms }} ms</template>
        </el-table-column>
        <el-table-column prop="error" label="错误" min-width="200" show-overflow-tooltip />
        <el-table-column prop="created_at" label="时间" width="160" />
      </el-table>
      <el-empty v-if="!history.length" description="暂无执行记录" :image-size="60" />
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
  apiCreateScript, apiDeleteScript, apiRunScript, apiScript,
  apiScriptRuns, apiScripts, apiUpdateScript,
} from '@/api/script'

const projects = ref([])
const userStore = useUserStore()
const projectId = ref(null) // 默认不选中，留给用户选择
const scripts = ref([])
const current = ref(null)
const currentId = ref(null)

const saving = ref(false)
const running = ref(false)
const opening = ref(false)
const busy = computed(() => saving.value || running.value || opening.value)
const output = ref(null)

const historyVisible = ref(false)
const history = ref([])

const outLabel = (s) => ({ success: '成功', failed: '失败', error: '异常' }[s] || s)
const outType = (s) => ({ success: 'success', failed: 'danger', error: 'warning' }[s] || 'info')
const prettyResult = computed(() => {
  try {
    return JSON.stringify(output.value.result, null, 2)
  } catch {
    return String(output.value.result)
  }
})

async function onProjectChange() {
  current.value = null
  currentId.value = null
  output.value = null
  if (!projectId.value) { scripts.value = []; return }
  scripts.value = await apiScripts(projectId.value)
}

async function selectScript(id) {
  if (busy.value) return
  opening.value = true
  try {
    const selected = await apiScript(id)
    current.value = selected
    currentId.value = selected.id
    output.value = null
  } catch { /* 请求层已提示 */ }
  finally { opening.value = false }
}

async function createScript() {
  if (busy.value || !projectId.value) return
  const { value: name } = await ElMessageBox.prompt('给脚本起个名字', '新建脚本', {
    inputPlaceholder: '输入脚本名称，如：登录链路脚本',
    inputPattern: /\S+/,
    inputErrorMessage: '名称不能为空',
  }).catch(() => ({ value: null }))
  if (!name) return
  const s = await apiCreateScript(projectId.value, {
    name: name.trim(),
    description: '',
    code: '', // 后端会填默认模板
  })
  await onProjectChange()
  await selectScript(s.id)
  ElMessage.success('已创建，默认模板已填入')
}

async function save(silent = false) {
  if (saving.value || !currentId.value) return false
  saving.value = true
  try {
    const s = await apiUpdateScript(currentId.value, {
      name: current.value.name,
      description: current.value.description || '',
      code: current.value.code,
    })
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
    output.value = await apiRunScript(id, {})
  } catch (e) {
    /* 已提示 */
  } finally {
    running.value = false
  }
}

async function showHistory() {
  history.value = await apiScriptRuns(currentId.value)
  historyVisible.value = true
}

async function removeScript() {
  if (busy.value || !currentId.value) return
  await ElMessageBox.confirm(`确定删除脚本「${current.value?.name}」？执行历史会一并删除`, '提示', { type: 'warning' })
  await apiDeleteScript(currentId.value)
  ElMessage.success('已删除')
  await onProjectChange()
}

async function refreshList() {
  if (!projectId.value) return
  scripts.value = await apiScripts(projectId.value)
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
.script-page { display: flex; flex-direction: column; gap: 16px; }
.panel { background: #fff; border: 1px solid #e6e8ef; border-radius: 8px; }
.toolbar { padding: 12px 16px; display: flex; align-items: center; gap: 14px; }
.tip { font-size: 12px; color: #6f7689; }
.list-card, .editor-card, .output-card { border-radius: 10px; }
.script-item {
  padding: 10px 12px; border-radius: 6px; cursor: pointer;
  border: 1px solid transparent; margin-bottom: 8px;
}
.script-item:hover { background: #f7f8fa; }
.script-item.active { background: #eef0ff; border-color: #dcdffb; }
.s-name { font-size: 13px; font-weight: 550; }
.s-meta { color: #8f96a8; font-size: 11px; margin-top: 5px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.meta-line { display: flex; gap: 10px; margin-bottom: 10px; }
.code-help { margin-top: 8px; font-size: 11px; color: #8f96a8; }
.mono { font-family: Consolas, Monaco, monospace; font-size: 12px; }
.out-head { display: flex; align-items: center; gap: 10px; }
.muted { color: #9aa1b2; }
.out-error {
  background: #fdf2f2; border: 1px solid #f5c2c2; border-radius: 6px;
  padding: 10px 12px; margin-bottom: 10px; color: #c0392b;
  white-space: pre-wrap; max-height: 200px; overflow: auto;
}
.out-block { margin-top: 10px; }
.out-label { font-size: 12px; color: #6f7689; margin-bottom: 6px; }
.out-pre {
  margin: 0; background: #f7f8fa; border: 1px solid #eef0f5; border-radius: 6px;
  padding: 10px 12px; white-space: pre-wrap; max-height: 260px; overflow: auto;
  line-height: 1.6;
}
.out-pre.ok { border-color: #d5ecd9; background: #f4faf5; }
</style>

<template>
  <div class="proto-page">
    <!-- 顶部：项目选择 + 新建 -->
    <div class="toolbar panel">
      <el-select v-model="projectId" placeholder="请选择项目" clearable style="width: 220px" @change="onProjectChange">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
      <el-button size="small" type="primary" plain :icon="Plus" :disabled="!projectId" @click="createCase">
        新建用例
      </el-button>
      <span class="tip">TCP / UDP / WebSocket / 自定义二进制报文：填写目标地址与报文，同步执行并校验响应</span>
    </div>

    <el-row :gutter="16" v-if="projectId">
      <!-- 左：用例列表 -->
      <el-col :span="7">
        <el-card shadow="never" class="list-card">
          <template #header>协议用例</template>
          <div
            v-for="c in cases"
            :key="c.id"
            class="proto-item"
            :class="{ active: currentId === c.id }"
            @click="selectCase(c.id)"
          >
            <div class="s-line">
              <el-tag size="small" :type="protoType(c.protocol)">{{ c.protocol }}</el-tag>
              <span class="s-name">{{ c.name }}</span>
            </div>
            <div class="s-meta">{{ c.host }}:{{ c.port }}{{ c.path }} · {{ c.updated_at }}</div>
          </div>
          <el-empty v-if="!cases.length" description="还没有用例，点击右上角新建" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 右：编辑 + 运行 -->
      <el-col :span="17">
        <el-card shadow="never" class="editor-card">
          <template #header>
            <div class="card-head">
              <span>{{ current ? `编辑用例 · ${current.name}` : '编辑用例' }}</span>
              <div>
                <el-button link type="danger" :disabled="!currentId" @click="removeCase">删除</el-button>
                <el-button link type="primary" :disabled="!currentId" @click="showHistory">执行历史</el-button>
                <el-button size="small" :loading="saving" :disabled="!currentId" @click="save(false)">保存</el-button>
                <el-button size="small" type="primary" :loading="running" :disabled="!currentId" @click="saveAndRun">
                  保存并运行
                </el-button>
              </div>
            </div>
          </template>

          <div v-if="current" class="editor-body">
            <div class="form-grid">
              <el-form-item label="名称" class="fi-name">
                <el-input v-model="current.name" size="small" placeholder="用例名称" />
              </el-form-item>
              <el-form-item label="协议" class="fi-proto">
                <el-select v-model="current.protocol" size="small">
                  <el-option label="TCP" value="TCP" />
                  <el-option label="UDP" value="UDP" />
                  <el-option label="WebSocket" value="WS" />
                </el-select>
              </el-form-item>
              <el-form-item label="主机" class="fi-host">
                <el-input v-model="current.host" size="small" placeholder="127.0.0.1" />
              </el-form-item>
              <el-form-item label="端口" class="fi-port">
                <el-input-number v-model="current.port" size="small" :min="0" :max="65535" controls-position="right" />
              </el-form-item>
              <el-form-item v-if="current.protocol === 'WS'" label="路径" class="fi-path">
                <el-input v-model="current.path" size="small" placeholder="/ws" />
              </el-form-item>
              <el-form-item label="超时(s)" class="fi-timeout">
                <el-input-number v-model="current.timeout" size="small" :min="1" :max="60" controls-position="right" />
              </el-form-item>
              <el-form-item label="报文类型" class="fi-pt">
                <el-select v-model="current.payload_type" size="small">
                  <el-option label="文本 UTF-8" value="text" />
                  <el-option label="十六进制" value="hex" />
                </el-select>
              </el-form-item>
              <el-form-item label="断言" class="fi-at">
                <el-select v-model="current.assert_type" size="small">
                  <el-option label="包含 contains" value="contains" />
                  <el-option label="相等 equals" value="equals" />
                  <el-option label="正则 regex" value="regex" />
                  <el-option label="字节包含 hex_contains" value="hex_contains" />
                  <el-option label="不校验 none" value="none" />
                </el-select>
              </el-form-item>
              <el-form-item label="描述" class="fi-desc">
                <el-input v-model="current.description" size="small" placeholder="可选" />
              </el-form-item>
            </div>

            <div class="io-grid">
              <div class="io-col">
                <div class="io-label">请求报文 payload
                  <span class="mono muted">{{ current.payload_type === 'hex' ? '支持空格/逗号/0x，如 7F 0xAB' : 'UTF-8 文本' }}</span>
                </div>
                <el-input v-model="current.payload" type="textarea" :rows="6" class="mono"
                  spellcheck="false" placeholder="发送给服务端的报文" />
              </div>
              <div class="io-col">
                <div class="io-label">预期响应 expected
                  <span class="mono muted">{{ assertHint }}</span>
                </div>
                <el-input v-model="current.expected" type="textarea" :rows="6" class="mono"
                  spellcheck="false" placeholder="按上面的断言类型校验响应" />
              </div>
            </div>
          </div>
          <el-empty v-else description="从左侧选择一个用例开始编辑，或点右上角新建" :image-size="80" />
        </el-card>

        <!-- 运行输出 -->
        <el-card v-if="output" shadow="never" class="output-card">
          <template #header>
            <div class="card-head">
              <div class="out-head">
                <el-tag size="small" :type="outType(output.status)">{{ outLabel(output.status) }}</el-tag>
                <span class="mono muted">#{{ output.run_id }} · {{ output.duration_ms }} ms · {{ output.created_at }}</span>
              </div>
            </div>
          </template>
          <div v-if="output.assert_msg" class="assert-line">{{ output.assert_msg }}</div>
          <div v-if="output.error" class="out-error mono">{{ output.error }}</div>
          <div class="io-grid">
            <div class="io-col">
              <div class="out-label">已发送 sent</div>
              <pre class="mono out-pre">{{ output.sent || '(空)' }}</pre>
            </div>
            <div class="io-col">
              <div class="out-label">收到响应 received</div>
              <pre class="mono out-pre">{{ output.received || '(空)' }}</pre>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-empty v-if="!projectId" description="请选择项目后查看协议用例" :image-size="100" />

    <!-- 执行历史 -->
    <el-dialog v-model="historyVisible" title="执行历史" width="760px">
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
        <el-table-column prop="sent" label="发送" min-width="140" show-overflow-tooltip />
        <el-table-column prop="received" label="响应" min-width="140" show-overflow-tooltip />
        <el-table-column prop="assert_msg" label="断言" min-width="160" show-overflow-tooltip />
        <el-table-column prop="created_at" label="时间" width="150" />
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
import {
  apiCreateProtocolCase, apiDeleteProtocolCase, apiProtocolCase, apiProtocolCases,
  apiProtocolRuns, apiRunProtocolCase, apiUpdateProtocolCase,
} from '@/api/protocol'

const projects = ref([])
const projectId = ref(null) // 默认不选中
const cases = ref([])
const current = ref(null)
const currentId = ref(null)

const saving = ref(false)
const running = ref(false)
const output = ref(null)

const historyVisible = ref(false)
const history = ref([])

const protoType = (p) => ({ TCP: 'primary', UDP: 'warning', WS: 'success' }[p] || 'info')
const outLabel = (s) => ({ success: '成功', failed: '失败', error: '异常' }[s] || s)
const outType = (s) => ({ success: 'success', failed: 'danger', error: 'warning' }[s] || 'info')
const assertHint = computed(() => {
  const m = {
    contains: '响应文本包含此字符串',
    equals: '与响应文本完全相等',
    regex: '正则匹配响应文本',
    hex_contains: '响应字节包含此 hex 序列',
    none: '不校验，收到即通过',
  }
  return m[current.value?.assert_type] || ''
})

function blankCase(name) {
  return {
    name, protocol: 'TCP', host: '127.0.0.1', port: 0, path: '',
    payload: '', payload_type: 'text', assert_type: 'contains', expected: '',
    timeout: 5, enabled: true, description: '',
  }
}

async function onProjectChange() {
  current.value = null
  currentId.value = null
  output.value = null
  if (!projectId.value) { cases.value = []; return }
  cases.value = await apiProtocolCases(projectId.value)
}

async function selectCase(id) {
  currentId.value = id
  current.value = await apiProtocolCase(id)
  output.value = null
}

async function createCase() {
  const { value: name } = await ElMessageBox.prompt('给用例起个名字', '新建协议用例', {
    inputPlaceholder: '输入用例名称，如：登录协议 TCP',
    inputPattern: /\S+/,
    inputErrorMessage: '名称不能为空',
  }).catch(() => ({ value: null }))
  if (!name) return
  const c = await apiCreateProtocolCase(projectId.value, blankCase(name.trim()))
  await onProjectChange()
  await selectCase(c.id)
  ElMessage.success('已创建，请填写主机/端口与报文')
}

async function save(silent = false) {
  saving.value = true
  try {
    const s = await apiUpdateProtocolCase(currentId.value, { ...current.value })
    current.value = s
    if (!silent) ElMessage.success('已保存')
    await refreshList()
  } catch (e) {
    /* 已提示 */
  } finally {
    saving.value = false
  }
}

async function saveAndRun() {
  await save(true)
  running.value = true
  try {
    output.value = await apiRunProtocolCase(currentId.value, {})
  } catch (e) {
    /* 已提示 */
  } finally {
    running.value = false
  }
}

async function showHistory() {
  history.value = await apiProtocolRuns(currentId.value)
  historyVisible.value = true
}

async function removeCase() {
  await ElMessageBox.confirm(`确定删除用例「${current.value?.name}」？执行历史会一并删除`, '提示', { type: 'warning' })
  await apiDeleteProtocolCase(currentId.value)
  ElMessage.success('已删除')
  await onProjectChange()
}

async function refreshList() {
  if (!projectId.value) return
  cases.value = await apiProtocolCases(projectId.value)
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
.proto-page { display: flex; flex-direction: column; gap: 16px; }
.panel { background: #fff; border: 1px solid #e6e8ef; border-radius: 8px; }
.toolbar { padding: 12px 16px; display: flex; align-items: center; gap: 14px; }
.tip { font-size: 12px; color: #6f7689; }
.list-card, .editor-card, .output-card { border-radius: 10px; }
.proto-item {
  padding: 10px 12px; border-radius: 6px; cursor: pointer;
  border: 1px solid transparent; margin-bottom: 8px;
}
.proto-item:hover { background: #f7f8fa; }
.proto-item.active { background: #eef0ff; border-color: #dcdffb; }
.s-line { display: flex; align-items: center; gap: 8px; }
.s-name { font-size: 13px; font-weight: 550; }
.s-meta { color: #8f96a8; font-size: 11px; margin-top: 5px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.form-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px 12px; }
.form-grid :deep(.el-form-item) { margin-bottom: 8px; }
.fi-name { grid-column: span 2; }
.fi-desc { grid-column: span 4; }
.io-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 6px; }
.io-label, .out-label { font-size: 12px; color: #6f7689; margin-bottom: 6px; }
.io-label .muted { margin-left: 8px; }
.mono { font-family: Consolas, Monaco, monospace; font-size: 12px; }
.muted { color: #9aa1b2; }
.assert-line { font-size: 12px; color: #4f46e5; margin-bottom: 10px; }
.out-head { display: flex; align-items: center; gap: 10px; }
.out-error {
  background: #fdf2f2; border: 1px solid #f5c2c2; border-radius: 6px;
  padding: 10px 12px; margin-bottom: 10px; color: #c0392b;
  white-space: pre-wrap; max-height: 180px; overflow: auto;
}
.out-pre {
  margin: 0; background: #f7f8fa; border: 1px solid #eef0f5; border-radius: 6px;
  padding: 10px 12px; white-space: pre-wrap; max-height: 240px; overflow: auto; line-height: 1.6;
}
@media (max-width: 1100px) {
  .form-grid { grid-template-columns: repeat(2, 1fr); }
  .io-grid { grid-template-columns: 1fr; }
}
</style>

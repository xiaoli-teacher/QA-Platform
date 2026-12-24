<template>
  <div class="doc-page">
    <!-- 顶部：项目选择 + LLM 状态 -->
    <div class="toolbar panel">
      <el-select v-model="projectId" placeholder="请选择项目" clearable style="width: 220px" @change="onProjectChange">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
      <el-tag size="small" :type="llmOk ? 'success' : 'danger'">{{ llmOk ? 'LLM 已配置' : 'LLM 未配置' }}</el-tag>
      <el-button size="small" plain :loading="probing" :disabled="!llmOk" @click="probeLlm">测试 LLM 连接</el-button>
      <span class="tip">上传需求 / 策划文档（docx·pdf·md·txt）或粘贴文本，AI 输出测试点：可标记完成、加备注、导出、一键转接口用例</span>
      <span v-if="llmInfo" class="tip mono">{{ llmInfo }}</span>
    </div>

    <el-empty v-if="!projectId" description="请选择项目后开始导入" :image-size="100" />

    <template v-else>
      <!-- 导入区 -->
      <div class="panel import-panel">
        <div class="import-head">
          <h3>导入文档</h3>
          <el-radio-group v-model="mode" size="small">
            <el-radio-button value="upload">上传文件</el-radio-button>
            <el-radio-button value="paste">粘贴文本</el-radio-button>
          </el-radio-group>
        </div>

        <el-upload
          v-if="mode === 'upload'"
          ref="uploaderRef"
          drag
          :auto-upload="false"
          :limit="1"
          :on-change="onFileChange"
          accept=".docx,.pdf,.md,.txt"
          class="uploader"
        >
          <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
          <div class="el-upload__text">拖拽文件到这里，或<em>点击选择</em></div>
          <template #tip>
            <div class="el-upload__tip">支持 docx / pdf / md / txt，10MB 以内；生成一次消耗一次 LLM 调用</div>
          </template>
        </el-upload>
        <el-input
          v-else
          v-model="pasteText"
          type="textarea"
          :rows="7"
          placeholder="把需求描述 / 策划案内容粘贴到这里…"
        />

        <div class="import-actions">
          <el-button type="primary" :loading="generating" :disabled="!canGenerate" @click="generate">
            {{ generating ? '生成中，约需十几秒…' : '生成测试点' }}
          </el-button>
        </div>
      </div>

      <!-- 测试点结果 -->
      <div v-if="record" class="panel points-panel">
        <div class="points-head">
          <h3>测试点（{{ record.point_count }} 个）<span class="tip">来自 {{ record.filename }}</span></h3>
          <div class="points-ops">
            <span class="tip" style="margin-right: 8px">已勾选 {{ checked.length }} 个</span>
            <el-checkbox v-model="enableAfterConvert" size="small">转换后启用</el-checkbox>
            <el-button size="small" type="primary" :loading="converting" :disabled="!checked.length" @click="convert">
              转为接口用例
            </el-button>
            <el-dropdown @command="exportPoints">
              <el-button size="small" plain>导出<el-icon class="el-icon--right"><ArrowDown /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="csv">Excel（CSV）</el-dropdown-item>
                  <el-dropdown-item command="md">Markdown</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button size="small" plain @click="restart">重新导入</el-button>
          </div>
        </div>

        <el-collapse v-if="record.context">
          <el-collapse-item title="参考资料与 Skill">
            <div v-if="!record.context.documents.length && !record.context.skills.length">本次生成未匹配项目资料或 Skill。</div>
            <div v-for="doc in record.context.documents" :key="'doc-' + doc.id">{{ doc.title }} · v{{ doc.revision }}</div>
            <div v-for="skill in record.context.skills" :key="'skill-' + skill.id">{{ skill.name }} · v{{ skill.revision }}</div>
          </el-collapse-item>
        </el-collapse>
        <el-table
          ref="pointTable"
          :data="record.points"
          size="small"
          max-height="430"
          @selection-change="onSelectionChange"
        >
          <el-table-column type="selection" width="42" />
          <el-table-column label="完成" width="56">
            <template #default="{ $index }">
              <el-checkbox v-model="record.points[$index].done" @change="savePoints" />
            </template>
          </el-table-column>
          <el-table-column prop="module" label="模块" width="110" show-overflow-tooltip />
          <el-table-column prop="title" label="测试点" min-width="180" show-overflow-tooltip />
          <el-table-column prop="priority" label="优先级" width="70">
            <template #default="{ row }">
              <el-tag size="small" :type="row.priority === 'P0' ? 'danger' : row.priority === 'P1' ? 'warning' : 'info'">
                {{ row.priority }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="前置 / 步骤 / 预期" min-width="280">
            <template #default="{ row }">
              <div class="p-detail">
                <div><b>前置：</b>{{ row.precondition }}</div>
                <div><b>步骤：</b>{{ (row.steps || []).join(' → ') || '-' }}</div>
                <div><b>预期：</b>{{ row.expected }}</div>
                <div v-if="row.note"><b>备注：</b>{{ row.note }}</div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="接口信息" width="150">
            <template #default="{ row }">
              <span v-if="row.api" class="mono">{{ row.api.method }} {{ row.api.url }}</span>
              <el-tag v-else size="small" type="info">功能测试点</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="80">
            <template #default="{ $index }">
              <el-button link type="primary" size="small" @click="openNote($index)">备注</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="convert-tip tip">* 带「接口信息」的测试点才会转成用例；功能类测试点保留在本页供人工执行参考（可标记完成、加备注、导出）。</div>
      </div>

      <!-- 历史导入 -->
      <div class="panel history-panel">
        <h3>历史导入</h3>
        <el-table v-if="history.length" :data="history" size="small" @row-click="openRecord">
          <el-table-column prop="id" label="#" width="60" />
          <el-table-column prop="filename" label="文档" min-width="180" show-overflow-tooltip />
          <el-table-column prop="point_count" label="测试点数" width="90" />
          <el-table-column label="已转用例" width="90">
            <template #default="{ row }">{{ (row.case_ids || []).length }}</template>
          </el-table-column>
          <el-table-column prop="created_at" label="时间" width="160" />
          <el-table-column label="操作" width="90">
            <template #default="{ row }">
              <el-popconfirm title="删除该导入记录？" @confirm="removeRecord(row)">
                <template #reference>
                  <el-button link type="danger" size="small" @click.stop>删除</el-button>
                </template>
              </el-popconfirm>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else description="暂无导入记录" :image-size="55" />
      </div>
    </template>

    <!-- 备注编辑弹窗 -->
    <el-dialog v-model="noteVisible" title="测试点备注" width="520px">
      <div class="note-title tip">{{ noteRow?.title }}</div>
      <el-input v-model="noteText" type="textarea" :rows="4" maxlength="500" show-word-limit
        placeholder="记录执行情况、缺陷链接、环境差异等" />
      <template #footer>
        <el-button @click="noteVisible = false">取消</el-button>
        <el-button type="primary" @click="saveNote">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, UploadFilled } from '@element-plus/icons-vue'
import request from '@/api/request'
import { apiProjects } from '@/api/case'
import {
  apiConvertPoints, apiDeleteDocImport, apiDocImport, apiDocImports, apiImportDoc,
  apiImportDocText, apiLlmProbe, apiSavePoints,
} from '@/api/doc'

const projects = ref([])
const projectId = ref(null) // 默认选中第一个项目（可清空切换）
const llmOk = ref(false)
const probing = ref(false)
const llmInfo = ref('')

const mode = ref('upload')
const file = ref(null)
const pasteText = ref('')
const generating = ref(false)
const record = ref(null)
const checked = ref([])
const converting = ref(false)
const enableAfterConvert = ref(false)
const history = ref([])

const noteVisible = ref(false)
const noteText = ref('')
const noteIndex = ref(-1)
const noteRow = computed(() => (noteIndex.value >= 0 ? record.value?.points?.[noteIndex.value] : null))
const uploaderRef = ref()

const canGenerate = computed(() => (mode.value === 'upload' ? !!file.value : !!pasteText.value.trim()))

function onFileChange(f) {
  file.value = f.raw || null
}

async function onProjectChange() {
  record.value = null
  checked.value = []
  if (!projectId.value) { history.value = []; return }
  await loadLlm()
  await loadHistory()
}

async function loadLlm() {
  try {
    const d = await request.get('/doc-imports/llm-status')
    llmOk.value = !!d.configured
    if (d.configured) {
      llmInfo.value = `${d.model} · 超时 ${d.timeout}s · 文档≤${d.max_chars}字 · 测试点≤${d.max_points}条`
    }
  } catch {
    llmOk.value = false
  }
}

async function probeLlm() {
  probing.value = true
  llmInfo.value = '正在测试连接…'
  try {
    const d = await apiLlmProbe()
    if (d.ok) {
      llmInfo.value = `连接正常 · ${d.elapsed_ms}ms · 回复：${d.reply}`
      ElMessage.success('LLM 连接正常')
    } else {
      llmInfo.value = `连接失败：${d.error}`
      ElMessage.error('LLM 连接失败，请检查配置')
    }
  } catch (e) {
    llmInfo.value = '连接失败，请查看后端日志'
  } finally {
    probing.value = false
  }
}

async function generate() {
  generating.value = true
  try {
    if (mode.value === 'upload') {
      const fd = new FormData()
      fd.append('file', file.value)
      record.value = await apiImportDoc(projectId.value, fd)
    } else {
      // 纯文本走 JSON 接口，避免 multipart 表单对 file 的 422 校验坑
      record.value = await apiImportDocText(projectId.value, pasteText.value)
    }
    checked.value = []
    ElMessage.success(`已生成 ${record.value.point_count} 个测试点`)
    loadHistory()
  } catch (e) {
    /* 已提示 */
  } finally {
    generating.value = false
  }
}

function onSelectionChange(rows) {
  checked.value = rows.map((r) => record.value.points.indexOf(r))
}

async function convert() {
  converting.value = true
  try {
    const d = await apiConvertPoints(record.value.id, checked.value, enableAfterConvert.value)
    const skip = (d.skipped || []).length
    const suffix = d.created && !enableAfterConvert.value ? '（未启用，去「接口用例」页核对后开启）' : ''
    ElMessageBox.alert(
      `成功创建 ${d.created} 条用例${suffix}` +
      (skip ? `\n\n另有 ${skip} 条缺少或含无效接口信息，未转换。` : '') +
      ((d.warnings || []).length ? `\n\n${d.warnings.length} 条需补充配置，已保持停用：\n` +
        d.warnings.slice(0, 3).map(item => `${item.title}：${item.issues.join('；')}`).join('\n') +
        (d.warnings.length > 3 ? `\n其余 ${d.warnings.length - 3} 条提示已省略，请核对草稿后再启用。` : '') : ''),
      '转换结果', { type: (d.warnings || []).length ? 'warning' : 'success' },
    )
    loadHistory()
  } catch (e) {
    /* 已提示 */
  } finally {
    converting.value = false
  }
}

// ---- 重新导入：清空当前结果回到导入区 ----
function restart() {
  record.value = null
  checked.value = []
  file.value = null
  pasteText.value = ''
  uploaderRef.value?.clearFiles()
}

// ---- 人工编辑：完成标记 / 备注 ----
async function savePoints() {
  try {
    await apiSavePoints(record.value.id, record.value.points)
  } catch (e) {
    /* 已提示 */
  }
}

function openNote(index) {
  noteIndex.value = index
  noteText.value = record.value.points[index].note || ''
  noteVisible.value = true
}

async function saveNote() {
  record.value.points[noteIndex.value].note = noteText.value.trim()
  await savePoints()
  noteVisible.value = false
  ElMessage.success('备注已保存')
}

// ---- 导出：Excel(CSV) / Markdown ----
function download(filename, content, mime) {
  const blob = new Blob([content], { type: mime })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  a.click()
  URL.revokeObjectURL(a.href)
}

const csvCell = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`

function exportPoints(fmt) {
  const points = record.value.points
  const doneCount = points.filter((p) => p.done).length
  const base = record.value.filename.replace(/\.[^.]+$/, '').slice(0, 40)
  if (fmt === 'csv') {
    const rows = [['模块', '标题', '优先级', '前置条件', '操作步骤', '预期结果', '接口信息', '状态', '备注']]
    for (const p of points) {
      rows.push([
        p.module, p.title, p.priority, p.precondition, (p.steps || []).join(' → '), p.expected,
        p.api ? `${p.api.method} ${p.api.url}` : '', p.done ? '已完成' : '未完成', p.note || '',
      ])
    }
    // \uFEFF BOM：让 Excel 正确识别 UTF-8 中文
    download(`${base}-测试点.csv`, '\uFEFF' + rows.map((r) => r.map(csvCell).join(',')).join('\r\n'),
      'text/csv;charset=utf-8')
  } else {
    const lines = [
      `# 测试点 · ${record.value.filename}`,
      `> 共 ${points.length} 条，已完成 ${doneCount} 条`,
      '',
    ]
    const byModule = {}
    for (const p of points) (byModule[p.module] ||= []).push(p)
    for (const [mod, ps] of Object.entries(byModule)) {
      lines.push(`## ${mod}`, '')
      for (const p of ps) {
        lines.push(`- [${p.done ? 'x' : ' '}] **${p.title}**（${p.priority}）`)
        lines.push(`  - 前置：${p.precondition}`)
        lines.push(`  - 步骤：${(p.steps || []).join(' → ') || '-'}`)
        lines.push(`  - 预期：${p.expected}`)
        if (p.api) lines.push(`  - 接口：${p.api.method} ${p.api.url}`)
        if (p.note) lines.push(`  > 备注：${p.note}`)
      }
      lines.push('')
    }
    download(`${base}-测试点.md`, lines.join('\n'), 'text/markdown;charset=utf-8')
  }
  ElMessage.success('已导出')
}

async function loadHistory() {
  history.value = await apiDocImports(projectId.value)
}

async function openRecord(row) {
  record.value = await apiDocImport(row.id)
  checked.value = []
}

async function removeRecord(row) {
  await apiDeleteDocImport(row.id)
  ElMessage.success('已删除')
  if (record.value?.id === row.id) record.value = null
  loadHistory()
}

onMounted(async () => {
  projects.value = await apiProjects()
  if (projects.value.length) {
    projectId.value = projects.value[0].id
    await loadLlm()
    await loadHistory()
  } else {
    loadLlm()
  }
})
</script>

<style scoped>
.doc-page { display: flex; flex-direction: column; gap: 16px; }
.panel { background: #fff; border: 1px solid #e6e8ef; border-radius: 8px; }
.toolbar { padding: 12px 16px; display: flex; align-items: center; gap: 14px; }
.tip { font-size: 12px; color: #6f7689; }
.import-panel, .points-panel, .history-panel { padding: 12px 16px 16px; }
.import-head, .points-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.import-head h3, .points-head h3, .history-panel h3 { margin: 0; font-size: 15px; }
.points-ops { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.note-title { margin-bottom: 10px; font-size: 13px; color: #16192b; }
.uploader { width: 100%; }
.import-actions { margin-top: 12px; }
.mono { font-family: Consolas, Monaco, monospace; font-size: 12px; }
.p-detail { font-size: 12px; color: #6f7689; line-height: 1.7; }
.p-detail b { color: #4a5062; font-weight: 550; }
.convert-tip { margin-top: 8px; }
.history-panel { min-height: 120px; }
</style>

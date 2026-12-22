<template>
  <section class="qa">
    <header class="hero">
      <div>
        <h1>QA 助手</h1>
        <p>按项目维护测试资料、复用测试方法并开展问答。</p>
      </div>
      <el-select v-model="project" placeholder="选择项目" aria-label="选择项目" :disabled="busy || saving">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
    </header>

    <el-empty v-if="!project" description="请选择项目开始使用">
      <el-button @click="$router.push('/projects')">项目管理</el-button>
    </el-empty>
    <el-tabs v-else v-model="tab">
      <el-tab-pane label="智能问答" name="ask">
        <div class="workspace">
          <aside class="surface history">
            <el-button plain :disabled="busy" @click="newChat">＋ 新对话</el-button>
            <h3>最近问答</h3>
            <div v-for="run in history" :key="run.id" class="history-row">
              <button type="button" :disabled="busy"
                :class="{ selected: conversation.at(-1)?.id === run.id }"
                @click="openChat(run.id)">{{ run.question }}</button>
              <el-button link type="danger" :disabled="busy" @click="removeRun(run.id)">删除</el-button>
            </div>
            <small v-if="historyLoading">正在加载记录…</small>
            <el-button v-else-if="historyError" link type="primary" @click="loadHistory">加载失败，重试</el-button>
            <small v-else-if="!history.length">暂无记录</small>
          </aside>
          <div class="surface chat">
            <div v-if="!conversation.length && !busy" class="welcome">
              <h2>今天要验证什么？</h2>
              <div class="suggestions">
                <el-button v-for="prompt in prompts" :key="prompt" plain @click="question = prompt">
                  {{ prompt }}
                </el-button>
              </div>
            </div>
            <div v-for="run in conversation" :key="run.id" class="turn">
              <div class="question">{{ run.question }}</div>
              <div class="answer">{{ run.answer }}</div>
              <el-collapse v-if="run.context.documents.length || run.context.skills.length">
                <el-collapse-item title="参考资料与 Skill">
                  <div class="sources">
                    <el-tag v-for="doc in run.context.documents" :key="doc.id" type="info">
                      {{ doc.title }} · v{{ doc.revision }}
                    </el-tag>
                    <el-tag v-for="skill in run.context.skills" :key="skill.id" type="success">
                      {{ skill.name }} · v{{ skill.revision }}
                    </el-tag>
                  </div>
                </el-collapse-item>
              </el-collapse>
              <small v-else>本轮使用通用测试建议</small>
            </div>
            <p v-if="busy" role="status">正在准备回复…</p>
            <form class="composer" @submit.prevent="send">
              <el-input v-model="question" type="textarea" :rows="3" maxlength="4000" show-word-limit
                placeholder="输入测试问题，可继续追问" aria-label="测试问题" :disabled="busy" />
              <div class="composer-actions">
                <router-link to="/doc-import">从文档生成测试点</router-link>
                <el-button native-type="submit" type="primary" :loading="busy"
                  :disabled="!question.trim()">发送</el-button>
              </div>
            </form>
          </div>
        </div>
      </el-tab-pane>
      <el-tab-pane label="测试知识库" name="knowledge" />
      <el-tab-pane label="测试 Skills" name="skills" />
    </el-tabs>

    <section v-if="project && tab !== 'ask'" v-loading="loading" class="surface assets">
      <div class="asset-head">
        <p>{{ isSkill ? '维护适用于问答和用例生成的测试方法。' : '维护需求、业务规则和回归经验，助手会检索相关片段。' }}</p>
        <el-button type="primary" @click="edit()">新增{{ isSkill ? ' Skill' : '条目' }}</el-button>
      </div>
      <el-alert v-if="assetsError" title="条目加载失败" type="error" :closable="false">
        <el-button link type="primary" @click="loadAssets">重试</el-button>
      </el-alert>
      <el-table v-else :data="entries" :empty-text="loading ? '正在加载…' : '暂无条目'">
        <el-table-column :label="isSkill ? '名称' : '标题'" min-width="180">
          <template #default="{ row }">{{ row.title || row.name }}</template>
        </el-table-column>
        <el-table-column :label="isSkill ? '适用任务' : '分类'" min-width="120">
          <template #default="{ row }">{{ row.category || taskLabels[row.task] }}</template>
        </el-table-column>
        <el-table-column label="版本" prop="revision" width="75" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="130">
          <template #default="{ row }">
            <el-button link type="primary" @click="edit(row)">编辑</el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="page > 1 || more" class="pager">
        <el-button :disabled="page === 1" @click="page--">上一页</el-button>
        <span>第 {{ page }} 页</span>
        <el-button :disabled="!more" @click="page++">下一页</el-button>
      </div>
    </section>

    <el-dialog v-model="editing" :title="form.id ? '编辑条目' : '新增条目'" width="min(640px, 94vw)"
      :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving">
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item :label="isSkill ? '名称' : '标题'">
          <el-input v-model="form.title" :maxlength="isSkill ? 100 : 160" />
        </el-form-item>
        <el-form-item v-if="isSkill" label="适用任务">
          <el-select v-model="form.task">
            <el-option v-for="(label, key) in taskLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item v-else label="分类">
          <el-input v-model="form.category" maxlength="32" />
        </el-form-item>
        <el-form-item :label="isSkill ? '测试方法' : '知识正文'">
          <el-input v-model="form.content" type="textarea" :rows="9"
            :maxlength="isSkill ? 1200 : 16000" show-word-limit />
        </el-form-item>
        <el-form-item label="启用"><el-switch v-model="form.enabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editing = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!form.title.trim() || !form.content.trim()"
          @click="save">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import request from '@/api/request'

const projects = ref([])
const project = ref()
const tab = ref('ask')
const isSkill = computed(() => tab.value === 'skills')
const history = ref([])
const historyLoading = ref(false)
const historyError = ref(false)
const conversation = ref([])
const question = ref('')
const busy = ref(false)
const entries = ref([])
const page = ref(1)
const more = ref(false)
const loading = ref(false)
const assetsError = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = ref({})
let historyRequest = 0
let assetsRequest = 0
const taskLabels = { all: '全部任务', ask: '智能问答', generate: '用例生成' }
const prompts = ['按项目需求整理核心回归场景', '为订单状态变化补充边界测试', '整理测试报告需要包含的内容']
const url = (id = project.value) => `/projects/${id}/qa-runs`
const assets = () => `/projects/${project.value}/qa-assets/${tab.value}`

onMounted(async () => {
  try {
    projects.value = await request.get('/projects')
    project.value = projects.value[0]?.id
  } catch { /* 请求层已提示 */ }
})

async function loadHistory() {
  const generation = ++historyRequest
  historyLoading.value = true
  historyError.value = false
  try {
    const rows = await request.get(url())
    if (generation === historyRequest) history.value = rows
  } catch {
    if (generation === historyRequest) historyError.value = true
  } finally {
    if (generation === historyRequest) historyLoading.value = false
  }
}

async function loadAssets() {
  const generation = ++assetsRequest
  const path = assets()
  loading.value = true
  assetsError.value = false
  entries.value = []
  more.value = false
  try {
    const result = await request.get(path, { params: { page: page.value } })
    if (generation === assetsRequest) {
      entries.value = result.items
      more.value = result.more
    }
  } catch {
    if (generation === assetsRequest) assetsError.value = true
  } finally {
    if (generation === assetsRequest) loading.value = false
  }
}

function newChat() {
  conversation.value = []
  question.value = ''
}

watch(project, () => {
  newChat()
  history.value = []
  if (project.value) loadHistory()
})
watch([project, tab], () => { page.value = 1 })
watch([project, tab, page], () => {
  assetsRequest++
  if (project.value && tab.value !== 'ask') loadAssets()
})

async function openChat(runId) {
  const id = project.value
  busy.value = true
  try {
    const rows = await request.get(`${url(id)}/${runId}`)
    if (id === project.value) {
      conversation.value = rows
      question.value = ''
    }
  } catch { /* 请求层已提示 */ }
  finally { busy.value = false }
}

async function removeRun(runId) {
  if (busy.value) return
  busy.value = true
  try {
    await ElMessageBox.confirm('删除这一轮问答？其他轮次会保留。', '删除问答', { type: 'warning' })
    await request.delete(`${url()}/${runId}`)
    conversation.value = conversation.value.filter(run => run.id !== runId)
    await loadHistory()
  } catch { /* 用户取消或请求层已提示 */ }
  finally { busy.value = false }
}

async function send() {
  const id = project.value
  if (!id || busy.value || !question.value.trim()) return
  busy.value = true
  try {
    const result = await request.post(url(id), {
      question: question.value.trim(), parent_id: conversation.value.at(-1)?.id,
    }, { timeout: 360000 })
    if (id === project.value) {
      conversation.value.push(result)
      question.value = ''
      loadHistory()
    }
  } catch { /* 保留问题供重试 */ }
  finally { busy.value = false }
}

function edit(row) {
  form.value = {
    id: row?.id, title: row?.title || row?.name || '',
    content: row?.content || row?.instructions || '', category: row?.category || '需求文档',
    task: row?.task || 'all', enabled: row?.enabled ?? true,
  }
  editing.value = true
}

async function save() {
  if (saving.value) return
  saving.value = true
  const path = assets()
  const { id, ...payload } = form.value
  try {
    if (id) await request.put(`${path}/${id}`, payload)
    else await request.post(path, payload)
    editing.value = false
    if (path === assets()) {
      if (!id && page.value !== 1) page.value = 1
      else await loadAssets()
    }
  } catch { /* 请求层已提示 */ }
  finally { saving.value = false }
}

async function remove(row) {
  const path = assets()
  try {
    await ElMessageBox.confirm(`删除「${row.title || row.name}」？`, '删除条目', { type: 'warning' })
    await request.delete(`${path}/${row.id}`)
    if (path === assets()) {
      if (entries.value.length === 1 && page.value > 1) page.value--
      else await loadAssets()
    }
  } catch { /* 用户取消或请求层已提示 */ }
}
</script>

<style scoped>
.qa { max-width: 1240px; margin: auto; color: #17263d; }
.hero { display: flex; gap: 20px; flex-wrap: wrap; justify-content: space-between; align-items: center;
  padding: 24px; border: 1px solid #d8e6ef; border-radius: 16px; background: #edf6fb; }
.hero h1 { margin: 0 0 8px; font-size: 28px; }
.hero p, .asset-head p { margin: 0; color: #52647b; }
.hero .el-select { width: 220px; }
.workspace { display: grid; grid-template-columns: minmax(160px, 220px) minmax(0, 1fr); gap: 16px; }
.surface { padding: 18px; background: white; border: 1px solid #dce5ef; border-radius: 14px; }
.history { align-self: start; }
.history h3 { font-size: 14px; }
.history-row { display: flex; align-items: center; gap: 4px; }
.history-row > button:first-child { min-width: 0; }
.history button:not(.el-button) { width: 100%; border: 0; text-align: left; background: transparent;
  padding: 9px; color: #334960; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
.history button.selected, .history button:hover { background: #eaf3fa; border-radius: 6px; }
.welcome { padding: 22px 0 28px; }
.welcome h2 { margin-top: 0; }
.suggestions, .sources, .asset-head, .pager, .composer-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.suggestions .el-button { margin: 0; }
.turn { margin-bottom: 22px; }
.question, .answer { white-space: pre-wrap; overflow-wrap: anywhere; padding: 12px; line-height: 1.65; }
.question { width: fit-content; margin-left: auto; background: #eaf3fa; border-radius: 12px 12px 0 12px; }
.answer { padding-left: 0; }
.turn small, .history small { color: #52647b; }
.composer { margin-top: 16px; }
.composer-actions, .asset-head { justify-content: space-between; margin-top: 10px; }
.composer-actions a { color: #236da6; }
.pager { justify-content: flex-end; margin-top: 12px; }
@media (max-width: 850px) { .workspace { grid-template-columns: minmax(0, 1fr); } }
</style>

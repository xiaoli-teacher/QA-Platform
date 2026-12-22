<template>
  <section class="environment-panel">
    <header>
      <div>
        <h3>执行环境</h3>
        <p>为同一项目设置开发、测试或预发地址。环境变量会覆盖同名项目变量和全局变量。</p>
      </div>
      <el-button type="primary" size="small" :disabled="!projectId" @click="edit()">新建环境</el-button>
    </header>
    <el-alert v-if="failed" title="执行环境加载失败" type="error" :closable="false">
      <el-button link type="primary" @click="reload">重试</el-button>
    </el-alert>
    <el-table v-else-if="environments.length || loading" v-loading="loading" :data="environments" size="small">
      <el-table-column prop="name" label="环境名称" min-width="120" />
      <el-table-column prop="base_url" label="Base URL" min-width="180" show-overflow-tooltip />
      <el-table-column label="配置版本" prop="revision" width="90" />
      <el-table-column label="操作" width="130">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="opening" @click="edit(row)">编辑</el-button>
          <el-popconfirm title="删除这个执行环境？" @confirm="remove(row)">
            <template #reference><el-button link type="danger">删除</el-button></template>
          </el-popconfirm>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-else :image-size="48" :description="projectId ? '当前只有项目默认环境' : '先在上方选择项目'" />

    <el-dialog v-model="visible" :title="environmentId ? '编辑执行环境' : '新建执行环境'"
      width="min(540px, 95vw)" :close-on-click-modal="!saving" :show-close="!saving" :close-on-press-escape="!saving">
      <el-form label-position="top" :disabled="saving || opening">
        <el-form-item label="环境名称"><el-input v-model="name" maxlength="80" placeholder="例如：博客本地开发" /></el-form-item>
        <el-form-item label="Base URL">
          <el-input v-model="baseUrl" maxlength="255" placeholder="例如：http://127.0.0.1:3000" />
        </el-form-item>
        <el-form-item label="环境变量（可选，JSON 对象）">
          <el-input v-model="variableText" type="textarea" :rows="6" placeholder='{"post_id":"1"}' />
        </el-form-item>
        <el-alert v-if="validation" :title="validation" type="warning" :closable="false" />
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="opening || !name.trim() || !baseUrl.trim()"
          @click="save">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<script setup>
import { ref, toRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { apiCreateEnvironment, apiDeleteEnvironment, apiEnvironment, apiUpdateEnvironment } from '@/api/env'
import { useEnvironments } from './useEnvironments'

const props = defineProps({ projectId: Number })
const { environments, loading, failed, reload } = useEnvironments(toRef(props, 'projectId'))
const visible = ref(false)
const saving = ref(false)
const opening = ref(false)
const environmentId = ref(null)
const name = ref('')
const baseUrl = ref('')
const variableText = ref('{}')
const validation = ref('')

watch(() => props.projectId, () => { visible.value = false })

async function edit(row) {
  if (opening.value || saving.value || !props.projectId) return
  const projectId = props.projectId
  let data = null
  if (row) {
    opening.value = true
    try { data = await apiEnvironment(projectId, row.id) }
    catch { return }
    finally { opening.value = false }
  }
  if (projectId !== props.projectId) return
  environmentId.value = data?.id ?? null
  name.value = data?.name || ''
  baseUrl.value = data?.base_url || ''
  variableText.value = JSON.stringify(data?.variables || {}, null, 2)
  validation.value = ''
  visible.value = true
}

async function save() {
  if (saving.value || !props.projectId) return
  const projectId = props.projectId
  validation.value = ''
  let variables
  try {
    variables = JSON.parse(variableText.value.trim() || '{}')
    if (!variables || typeof variables !== 'object' || Array.isArray(variables)
        || Object.values(variables).some(value => typeof value !== 'string')) {
      throw new Error('环境变量必须是 JSON 对象，变量值请使用字符串')
    }
  } catch (error) {
    validation.value = error instanceof SyntaxError ? '请输入有效的 JSON 对象' : error.message
    return
  }
  saving.value = true
  try {
    const payload = { name: name.value.trim(), base_url: baseUrl.value.trim(), variables }
    if (environmentId.value) await apiUpdateEnvironment(projectId, environmentId.value, payload)
    else await apiCreateEnvironment(projectId, payload)
    if (projectId === props.projectId) {
      visible.value = false
      await reload()
    }
    ElMessage.success('执行环境已保存')
  } catch { /* 请求层已提示 */ }
  finally { saving.value = false }
}

async function remove(row) {
  const projectId = props.projectId
  try {
    await apiDeleteEnvironment(projectId, row.id)
    if (projectId === props.projectId) await reload()
    ElMessage.success('执行环境已删除')
  } catch { /* 请求层已提示 */ }
}
</script>

<style scoped>
.environment-panel { margin-bottom: 16px; padding: 14px; border: 1px solid #e6e8ef; border-radius: 8px; background: #fff; }
header { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: start; }
h3 { margin: 0 0 4px; font-size: 15px; }
p { margin: 0 0 10px; font-size: 13px; color: #53647a; }
</style>

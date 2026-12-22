<template>
  <el-card shadow="never">
    <template #header>
      <strong>账号审核</strong>
      <p class="hint">审核通过后，普通账号仅能访问自己创建的项目。管理员身份通过服务器本地命令管理。</p>
    </template>
    <div class="filters">
      <el-radio-group v-model="status" :disabled="Boolean(acting)" @change="load(1)">
        <el-radio-button value="pending">待审核</el-radio-button>
        <el-radio-button value="approved">已通过</el-radio-button>
        <el-radio-button value="rejected">未通过</el-radio-button>
        <el-radio-button value="disabled">已停用</el-radio-button>
      </el-radio-group>
      <el-input v-model="keyword" clearable placeholder="搜索用户名" :disabled="Boolean(acting)"
        aria-label="搜索用户名" @keyup.enter="load(1)" @clear="load(1)" />
      <el-button :disabled="Boolean(acting)" @click="load(1)">查询</el-button>
    </div>
    <el-alert v-if="failed" title="账号列表加载失败，请重试" type="error" :closable="false" />
    <el-table :data="users" v-loading="loading" empty-text="暂无符合条件的账号">
      <el-table-column prop="username" label="用户名" min-width="140" />
      <el-table-column prop="nickname" label="昵称" min-width="120" />
      <el-table-column prop="email" label="邮箱" min-width="160" show-overflow-tooltip />
      <el-table-column prop="created_at" label="申请时间" width="170" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }"><el-tag :type="row.approval_status === 'pending' ? 'warning' : 'info'">
          {{ row.is_admin ? '管理员' : !row.is_active ? '已停用' : labels[row.approval_status] }}
        </el-tag></template>
      </el-table-column>
      <el-table-column prop="review_note" label="审核备注" min-width="150" show-overflow-tooltip />
      <el-table-column label="操作" width="170">
        <template #default="{ row }">
          <template v-if="!row.is_admin">
            <el-button v-if="row.approval_status !== 'approved' || !row.is_active" link type="primary"
              :disabled="Boolean(acting)" @click="review(row, 'approve')">通过</el-button>
            <el-button v-if="row.approval_status === 'pending'" link type="danger"
              :disabled="Boolean(acting)" @click="review(row, 'reject')">拒绝</el-button>
            <el-button v-if="row.approval_status === 'approved' && row.is_active" link type="danger"
              :disabled="Boolean(acting)" @click="review(row, 'suspend')">停用</el-button>
          </template>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="total" :current-page="page" :page-size="20" :total="total"
      layout="total, prev, pager, next" :disabled="loading || Boolean(acting)" @current-change="load" />
  </el-card>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiReviewUser, apiReviewUsers } from '@/api/auth'

const status = ref('pending'), keyword = ref(''), page = ref(1), total = ref(0)
const users = ref([]), loading = ref(false), failed = ref(false), acting = ref(null)
const labels = { pending: '待审核', approved: '已通过', rejected: '未通过' }
let requestId = 0

async function load(target = page.value) {
  const generation = ++requestId
  page.value = target
  loading.value = true
  failed.value = false
  try {
    const result = await apiReviewUsers({ status: status.value, keyword: keyword.value, page: target })
    if (generation !== requestId) return
    total.value = result.total
    const last = Math.max(1, Math.ceil(result.total / 20))
    if (target > last) return load(last)
    users.value = result.items
  } catch { if (generation === requestId) failed.value = true }
  finally { if (generation === requestId) loading.value = false }
}

async function review(user, decision) {
  if (acting.value) return
  acting.value = user.id
  try {
    let note = ''
    if (decision === 'reject') {
      const result = await ElMessageBox.prompt(`拒绝「${user.username}」的申请，可填写审核备注。`, '拒绝申请', {
        inputType: 'textarea', inputValidator: value => (value || '').length <= 256 || '备注最多 256 字',
      })
      note = result.value || ''
    } else {
      await ElMessageBox.confirm(decision === 'approve'
        ? `允许「${user.username}」登录并管理自己的项目？`
        : `停用「${user.username}」？该账号已有登录凭证也将立即失效。`, '确认审核', { type: 'warning' })
    }
    await apiReviewUser(user.id, { decision, version: user.version, note })
    ElMessage.success('审核结果已保存')
    await load()
  } catch (error) {
    if (error?.response?.status === 409) await load()
  } finally { acting.value = null }
}

onMounted(() => load(1))
</script>

<style scoped>
.hint { color: #68778b; font-size: 13px; font-weight: normal; line-height: 1.6; }
.filters { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
.filters .el-input { width: 220px; }
.el-pagination { margin-top: 16px; }
</style>

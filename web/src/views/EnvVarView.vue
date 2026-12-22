<template>
  <div>
    <div class="page-head">
      <div>
        <h2>环境变量</h2>
        <p class="sub">用例中用 <code>{{ varToken('变量名') }}</code> 引用；项目级同名变量覆盖全局。执行时自动注入，链路中提取的变量优先级最高。</p>
      </div>
      <el-button type="primary" :icon="Plus" :disabled="!userStore.isAdmin && !projects.length" @click="openCreate">新建变量</el-button>
    </div>

    <div class="toolbar">
      <el-select v-model="scope" style="width: 200px" @change="load">
        <el-option label="全部作用域" :value="-1" />
        <el-option v-if="userStore.isAdmin" label="全局" value="global" />
        <el-option label="项目级" value="project" />
      </el-select>
      <el-select v-model="projectId" placeholder="按项目筛选" :clearable="userStore.isAdmin" style="width: 220px" @change="load">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
    </div>

    <EnvironmentProfiles :project-id="projectId" />

    <el-table :data="filtered" v-loading="loading" size="small">
      <el-table-column label="作用域" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.scope === '全局' ? 'info' : 'primary'">{{ row.scope }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="name" label="变量名" width="180">
        <template #default="{ row }">
          <span class="mono var-name">{{ varToken(row.name) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="value" label="变量值" min-width="220" show-overflow-tooltip>
        <template #default="{ row }"><span class="mono">{{ row.value }}</span></template>
      </el-table-column>
      <el-table-column prop="description" label="说明" min-width="160" show-overflow-tooltip />
      <el-table-column prop="updated_at" label="更新时间" width="160" />
      <el-table-column label="操作" width="130" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
          <el-popconfirm title="确定删除？" @confirm="del(row)">
            <template #reference>
              <el-button link type="danger" size="small">删除</el-button>
            </template>
          </el-popconfirm>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="!filtered.length && !loading" description="还没有变量，点击右上角新建" />

    <el-dialog v-model="dlgVisible" :title="editing ? '编辑变量' : '新建变量'" width="480px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="95px">
        <el-form-item label="作用域">
          <el-radio-group v-model="form.scope">
            <el-radio-button v-if="userStore.isAdmin" value="global">全局</el-radio-button>
            <el-radio-button value="project">项目级</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.scope === 'project'" label="所属项目" prop="project_id">
          <el-select v-model="form.project_id" placeholder="选择项目" style="width: 100%">
            <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="变量名" prop="name">
          <el-input v-model="form.name" placeholder="如 test_user / token / base_url" class="mono" />
        </el-form-item>
        <el-form-item label="变量值" prop="value">
          <el-input v-model="form.value" type="textarea" :rows="3" placeholder="如 tester / http://127.0.0.1:8000" class="mono" />
        </el-form-item>
        <el-form-item label="说明" prop="description">
          <el-input v-model="form.description" placeholder="可选" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlgVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { apiProjects } from '@/api/case'
import { apiEnvVars, apiCreateEnvVar, apiUpdateEnvVar, apiDeleteEnvVar } from '@/api/env'
import EnvironmentProfiles from './EnvironmentProfiles.vue'
import { useUserStore } from '@/stores/user'

const varToken = (key) => '{' + '{' + key + '}' + '}'
const userStore = useUserStore()

const loading = ref(false)
const vars = ref([])
const projects = ref([])
const projectId = ref(null)
const scope = ref(-1)
const dlgVisible = ref(false)
const editing = ref(null)
const saving = ref(false)
const formRef = ref()
const form = reactive({ scope: 'global', project_id: null, name: '', value: '', description: '' })
const rules = {
  name: [{ required: true, message: '请输入变量名', trigger: 'blur' }],
  project_id: [{ required: true, message: '请选择项目', trigger: 'change' }],
}

const filtered = computed(() =>
  vars.value.filter((v) => scope.value === -1 || (scope.value === 'global' ? v.project_id === 0 : v.project_id !== 0))
)

async function load() {
  loading.value = true
  try {
    vars.value = await apiEnvVars(projectId.value || 0)
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editing.value = null
  Object.assign(form, { scope: userStore.isAdmin ? 'global' : 'project', project_id: projectId.value || null, name: '', value: '', description: '' })
  dlgVisible.value = true
}

function openEdit(row) {
  editing.value = row
  Object.assign(form, {
    scope: row.scope === '全局' ? 'global' : 'project',
    project_id: row.project_id, name: row.name, value: row.value, description: row.description,
  })
  dlgVisible.value = true
}

async function save() {
  await formRef.value.validate().catch(() => Promise.reject())
  saving.value = true
  try {
    const payload = {
      project_id: form.scope === 'global' ? 0 : form.project_id,
      name: form.name.trim(), value: form.value, description: form.description,
    }
    if (editing.value) {
      await apiUpdateEnvVar(editing.value.id, payload)
      ElMessage.success('已更新')
    } else {
      await apiCreateEnvVar(payload)
      ElMessage.success('创建成功')
    }
    dlgVisible.value = false
    load()
  } catch (e) {
    /* 已提示 */
  } finally {
    saving.value = false
  }
}

async function del(row) {
  await apiDeleteEnvVar(row.id)
  ElMessage.success('已删除')
  load()
}

onMounted(async () => {
  projects.value = await apiProjects()
  if (projects.value.length) projectId.value = projects.value[0].id
  load()
})
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
}
.page-head h2 { margin: 0 0 4px; font-size: 18px; }
.sub { margin: 0; font-size: 12px; color: #6f7689; }
.sub code { background: #f0f1f6; padding: 1px 5px; border-radius: 4px; color: #4f46e5; }
.toolbar { display: flex; gap: 10px; margin-bottom: 14px; }
.var-name { color: #4f46e5; font-weight: 600; }
.mono { font-family: Consolas, Monaco, monospace; }
</style>

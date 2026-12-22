<template>
  <div>
    <!-- 工具栏 -->
    <div class="toolbar">
      <el-input
        v-model="keyword"
        placeholder="搜索项目名称"
        clearable
        style="width: 220px"
        @keyup.enter="load"
        @clear="load"
      >
        <template #append>
          <el-button :icon="Search" @click="load" />
        </template>
      </el-input>
      <el-button type="primary" :icon="Plus" @click="openCreate">新建项目</el-button>
    </div>

    <!-- 项目卡片列表 -->
    <el-row v-if="projects.length" :gutter="16">
      <el-col v-for="p in projects" :key="p.id" :xs="24" :sm="12" :lg="8" :xl="6">
        <el-card shadow="hover" class="project-card" @click="goCases(p)">
          <div class="card-head">
            <span class="p-name">{{ p.name }}</span>
            <el-tag size="small" type="info">{{ p.case_count }} 条用例</el-tag>
          </div>
          <div class="p-url mono">{{ p.base_url || '未设置 Base URL' }}</div>
          <div class="p-desc">{{ p.description || '暂无描述' }}</div>
          <div class="card-foot">
            <span class="p-time">{{ p.created_at }}</span>
            <span class="ops" @click.stop>
              <el-button link type="primary" size="small" @click="openEdit(p)">编辑</el-button>
              <el-popconfirm title="删除项目会同时删除其下用例与记录，确定？" @confirm="del(p)">
                <template #reference>
                  <el-button link type="danger" size="small">删除</el-button>
                </template>
              </el-popconfirm>
            </span>
          </div>
        </el-card>
      </el-col>
    </el-row>
    <el-empty v-else description="还没有项目，点击右上角新建" />

    <!-- 新建/编辑弹窗 -->
    <el-dialog v-model="dlgVisible" :title="editing ? '编辑项目' : '新建项目'" width="480px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="项目名称" prop="name">
          <el-input v-model="form.name" placeholder="如：用户中心 / 战斗服务" />
        </el-form-item>
        <el-form-item label="Base URL" prop="base_url">
          <el-input v-model="form.base_url" placeholder="如：http://127.0.0.1:8000，用例只写路径" />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="form.description" type="textarea" :rows="2" placeholder="项目说明（可选）" />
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
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus, Search } from '@element-plus/icons-vue'
import { apiProjects, apiCreateProject, apiUpdateProject, apiDeleteProject } from '@/api/case'

const router = useRouter()
const keyword = ref('')
const projects = ref([])
const dlgVisible = ref(false)
const editing = ref(null)
const saving = ref(false)
const formRef = ref()
const form = reactive({ name: '', base_url: '', description: '' })
const rules = {
  name: [{ required: true, message: '请输入项目名称', trigger: 'blur' }],
}

async function load() {
  projects.value = await apiProjects(keyword.value)
}

function openCreate() {
  editing.value = null
  Object.assign(form, { name: '', base_url: '', description: '' })
  dlgVisible.value = true
}

function openEdit(p) {
  editing.value = p
  Object.assign(form, { name: p.name, base_url: p.base_url, description: p.description })
  dlgVisible.value = true
}

async function save() {
  await formRef.value.validate().catch(() => Promise.reject())
  saving.value = true
  try {
    if (editing.value) {
      await apiUpdateProject(editing.value.id, { ...form })
      ElMessage.success('已更新')
    } else {
      await apiCreateProject({ ...form })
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

async function del(p) {
  await apiDeleteProject(p.id)
  ElMessage.success('已删除')
  load()
}

function goCases(p) {
  router.push({ path: '/cases', query: { project_id: p.id } })
}

onMounted(load)
</script>

<style scoped>
.toolbar {
  display: flex;
  justify-content: space-between;
  margin-bottom: 16px;
}
.project-card {
  margin-bottom: 16px;
  cursor: pointer;
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.p-name {
  font-weight: 650;
  font-size: 15px;
}
.p-url {
  margin-top: 8px;
  font-size: 12px;
  color: #4f46e5;
  word-break: break-all;
}
.p-desc {
  margin-top: 6px;
  font-size: 12px;
  color: #6f7689;
  min-height: 18px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-foot {
  margin-top: 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.p-time {
  font-size: 12px;
  color: #9aa1b5;
}
.mono {
  font-family: Consolas, Monaco, monospace;
}
</style>

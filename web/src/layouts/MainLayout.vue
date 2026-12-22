<template>
  <el-container class="layout">
    <!-- 侧边导航：P2 起菜单随路由扩展 -->
    <el-aside :width="collapsed ? '64px' : '220px'" class="aside">
      <div class="brand">
        <div class="logo">QA</div>
        <span v-if="!collapsed" class="brand-name">QA Platform</span>
      </div>
      <el-menu id="main-navigation" :collapse="collapsed" :collapse-transition="false"
        :default-active="activeMenu" :default-openeds="opened" unique-opened router class="menu">
        <el-menu-item index="/dashboard">
          <el-icon><Odometer /></el-icon><span>工作台</span>
        </el-menu-item>
        <el-sub-menu v-for="group in groups" :key="group.id" :index="group.id">
          <template #title><el-icon><component :is="group.icon" /></el-icon>{{ group.label }}</template>
          <el-menu-item v-for="[path, label] in group.items" :key="path" :index="path">
            {{ label }}
          </el-menu-item>
        </el-sub-menu>
      </el-menu>

      <div v-if="!collapsed" class="env-badge">{{ envLabel }}</div>
    </el-aside>

    <el-container>
      <el-header class="header">
        <div class="header-start">
          <el-button text :icon="collapsed ? Expand : Fold" :aria-label="collapsed ? '展开导航' : '折叠导航'"
            :aria-expanded="!collapsed" aria-controls="main-navigation" @click="collapsed = !collapsed" />
          <span class="page-title">{{ route.meta.title }}</span>
        </div>
        <el-dropdown @command="onCommand">
          <span class="user-chip">
            <el-avatar :size="26" class="avatar">{{ avatarText }}</el-avatar>
            <span>{{ userStore.displayName }}</span>
            <el-icon><ArrowDown /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-if="userStore.isAdmin" command="review">账号审核</el-dropdown-item>
              <el-dropdown-item command="password">修改密码</el-dropdown-item>
              <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>

      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>

    <!-- 修改密码弹窗 -->
    <el-dialog v-model="pwdVisible" title="修改密码" width="420px">
      <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="80px">
        <el-form-item label="原密码" prop="old_password">
          <el-input v-model="pwdForm.old_password" type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input v-model="pwdForm.new_password" type="password" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdVisible = false">取消</el-button>
        <el-button type="primary" :loading="pwdLoading" @click="submitPassword">确定</el-button>
      </template>
    </el-dialog>
  </el-container>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, Document, Expand, Fold, Folder, MagicStick, Odometer, Timer, Tools } from '@element-plus/icons-vue'
import { apiChangePassword } from '@/api/auth'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const collapsed = ref(window.matchMedia('(max-width: 900px)').matches)

const groups = [
  { id: 'assets', label: '测试资产', icon: Folder, items: [
    ['/projects', '项目管理'], ['/env', '环境变量'], ['/cases', '接口用例'],
  ] },
  { id: 'execution', label: '自动化测试', icon: Timer, items: [
    ['/scripts', '测试脚本'], ['/protocol', '协议测试'], ['/unit-test', '单元测试'], ['/tasks', '任务调度'],
  ] },
  { id: 'ai', label: 'AI 工作区', icon: MagicStick, items: [
    ['/qa', 'QA 助手'], ['/doc-import', '用例输出'],
  ] },
  { id: 'tools', label: '测试工具', icon: Tools, items: [
    ['/test-tools/time', '时间戳转换'], ['/test-tools/json', 'JSON 工具'], ['/test-tools/pdf-to-word', 'PDF 转 Word'],
  ] },
  { id: 'results', label: '报告与帮助', icon: Document, items: [
    ['/reports', '测试报告'], ['/about', '系统介绍'],
  ] },
]
const opened = computed(() => groups.filter(group => group.items.some(([path]) => path === route.path))
  .map(group => group.id))
const activeMenu = computed(() => route.path)
const avatarText = computed(() => (userStore.user?.username || 'U')[0].toUpperCase())
const envLabel = computed(() => (import.meta.env.DEV ? 'DEV 本地开发' : 'PROD'))

function onCommand(cmd) {
  if (cmd === 'review') {
    router.push('/admin/users')
  } else if (cmd === 'logout') {
    ElMessageBox.confirm('确定退出登录吗？', '提示', { type: 'warning' })
      .then(() => {
        userStore.logout()
        router.push('/login')
      })
      .catch(() => {})
  } else if (cmd === 'password') {
    pwdVisible.value = true
  }
}

// ---- 修改密码 ----
const pwdVisible = ref(false)
const pwdLoading = ref(false)
const pwdFormRef = ref()
const pwdForm = reactive({ old_password: '', new_password: '' })
const pwdRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 12, max: 64, message: '密码需为 12-64 位', trigger: 'blur' },
    { pattern: /^(?=.*[A-Za-z])(?=.*\d).+$/, message: '密码需要包含字母和数字', trigger: 'blur' },
  ],
}

async function submitPassword() {
  await pwdFormRef.value.validate().catch(() => Promise.reject())
  pwdLoading.value = true
  try {
    await apiChangePassword(pwdForm)
    ElMessage.success('密码已修改，请重新登录')
    pwdVisible.value = false
    userStore.logout()
    router.push('/login')
  } catch (e) {
    /* 已提示 */
  } finally {
    pwdLoading.value = false
  }
}
</script>

<style scoped>
.layout {
  height: 100%;
}
.aside {
  background: #fff;
  border-right: 1px solid #e6e8ef;
  display: flex;
  flex-direction: column;
}
.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 16px 16px 14px;
}
.logo {
  flex: 0 0 30px;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: #4f46e5;
  color: #fff;
  display: grid;
  place-items: center;
  font-weight: 700;
  font-size: 13px;
}
.brand-name {
  font-weight: 650;
  font-size: 14px;
}
.menu {
  border-right: none;
  flex: 1;
  overflow: auto;
  padding: 4px 10px;
}
.menu.el-menu--collapse {
  width: 100%;
  padding: 4px 0;
  overflow: visible;
}
.header-start {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.menu :deep(.el-menu-item), .menu :deep(.el-sub-menu__title) {
  border-radius: 8px;
  height: 44px;
}
.menu :deep(.el-menu-item.is-active) {
  background: #edf4fc;
  font-weight: 600;
}
.page-title {
  color: #334960;
  font-weight: 600;
}
.env-badge {
  margin: 12px 20px 16px;
  padding: 6px 10px;
  font-size: 11px;
  color: #6f7689;
  background: #f5f6fa;
  border-radius: 6px;
  text-align: center;
}
.header {
  height: 54px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-bottom: 1px solid #e6e8ef;
}
.user-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: 13px;
  color: #16192b;
}
.avatar {
  background: #eef0ff;
  color: #4f46e5;
  font-weight: 600;
}
.main {
  padding: 20px;
  background: #f4f7fb;
  overflow: auto;
}
@media (max-width: 600px) {
  .header { padding-inline: 8px; }
  .header-start { gap: 4px; }
  .main { padding: 10px; }
  .user-chip > span:nth-child(2) { display: none; }
}
</style>

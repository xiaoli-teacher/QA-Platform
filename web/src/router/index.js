import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { title: '登录', public: true },
  },
  {
    path: '/register',
    name: 'register',
    component: () => import('@/views/RegisterView.vue'),
    meta: { title: '注册', public: true },
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      {
        path: 'admin/users', name: 'user-review',
        component: () => import('@/views/UserReviewView.vue'),
        meta: { title: '账号审核', admin: true },
      },
      {
        path: 'dashboard',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '工作台' },
      },
      {
        path: 'projects',
        name: 'projects',
        component: () => import('@/views/ProjectView.vue'),
        meta: { title: '项目管理' },
      },
      {
        path: 'cases',
        name: 'cases',
        component: () => import('@/views/CaseView.vue'),
        meta: { title: '接口用例' },
      },
      {
        path: 'scripts',
        name: 'scripts',
        component: () => import('@/views/ScriptView.vue'),
        meta: { title: '测试脚本' },
      },
      { path: 'test-tools', redirect: '/test-tools/time' },
      {
        path: 'test-tools/pdf-to-word',
        component: () => import('@/views/PdfToWordView.vue'),
        meta: { title: 'PDF 转 Word' },
      },
      {
        path: 'test-tools/json',
        component: () => import('@/views/TestToolsView.vue'),
        meta: { title: 'JSON 工具', tool: 'json' },
      },
      {
        path: 'test-tools/time',
        name: 'test-tools',
        component: () => import('@/views/TestToolsView.vue'),
        meta: { title: '时间戳转换' },
      },
      {
        path: 'qa',
        name: 'qa',
        component: () => import('@/views/QaView.vue'),
        meta: { title: 'QA 助手' },
      },
      {
        path: 'doc-import',
        name: 'doc-import',
        component: () => import('@/views/DocImportView.vue'),
        meta: { title: '用例输出' },
      },
      {
        path: 'protocol',
        name: 'protocol',
        component: () => import('@/views/ProtocolView.vue'),
        meta: { title: '协议测试' },
      },
      {
        path: 'unit-test',
        name: 'unit-test',
        component: () => import('@/views/UnitTestView.vue'),
        meta: { title: '单元测试' },
      },
      {
        path: 'env',
        name: 'env',
        component: () => import('@/views/EnvVarView.vue'),
        meta: { title: '环境变量' },
      },
      {
        path: 'tasks',
        name: 'tasks',
        component: () => import('@/views/TaskView.vue'),
        meta: { title: '任务调度' },
      },
      {
        path: 'reports',
        name: 'reports',
        component: () => import('@/views/ReportView.vue'),
        meta: { title: '测试报告' },
      },
      {
        path: 'about',
        name: 'about',
        component: () => import('@/views/AboutView.vue'),
        meta: { title: '系统介绍' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  document.title = `${to.meta.title || ''} · QA Platform`
  const token = localStorage.getItem('qa_token')
  if (!to.meta.public && !token) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.meta.public && token && (to.name === 'login' || to.name === 'register')) {
    return '/dashboard'
  }
  if (to.meta.admin) {
    const user = useUserStore()
    try { await user.fetchProfile() }
    catch { return '/login' }
    if (!user.isAdmin) return '/dashboard'
  }
  return true
})

export default router

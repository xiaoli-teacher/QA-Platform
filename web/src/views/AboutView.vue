<template>
  <main class="about">
    <header class="overview">
      <span class="eyebrow">从测试准备到回归反馈</span>
      <h1>QA Platform · 测试平台</h1>
      <p>集中维护测试资产，复用环境和测试数据，让接口验证、异步回归、失败定位与报告对比形成完整流程。</p>
      <div class="overview-links">
        <router-link to="/projects">创建测试项目 →</router-link>
        <router-link to="/cases">维护接口用例 →</router-link>
        <router-link to="/reports">查看测试报告 →</router-link>
      </div>
    </header>

    <section aria-labelledby="workflow-title">
      <h2 id="workflow-title">推荐使用流程</h2>
      <ol class="workflow">
        <li v-for="step in workflow" :key="step.name" class="card">
          <h3>{{ step.name }}</h3>
          <p>{{ step.description }}</p>
        </li>
      </ol>
    </section>

    <section aria-labelledby="modules-title">
      <h2 id="modules-title">功能导航</h2>
      <el-collapse v-model="expanded" class="module-groups">
        <el-collapse-item v-for="group in groups" :key="group.name" :name="group.name" :title="group.name">
          <div class="grid">
            <router-link v-for="module in group.modules" :key="module.path" :to="module.path" class="card module">
              <h3>{{ module.name }} <span aria-hidden="true">↗</span></h3>
              <p>{{ module.description }}</p>
            </router-link>
          </div>
        </el-collapse-item>
      </el-collapse>
    </section>

    <section aria-labelledby="architecture-title">
      <h2 id="architecture-title">技术如何支撑测试</h2>
      <div class="grid">
        <article v-for="layer in layers" :key="layer.name" class="card">
          <h3>{{ layer.name }}</h3>
          <p>{{ layer.description }}</p>
        </article>
      </div>
    </section>

    <section class="card boundaries" aria-labelledby="boundaries-title">
      <h2 id="boundaries-title">权限与使用边界</h2>
      <ul>
        <li>注册需管理员审核。普通账号仅访问自己创建的项目；管理员管理全部项目和全局变量，账号审核从右上角菜单进入。</li>
        <li>Python 脚本与 pytest 的执行仅管理员可用，采用独立进程、超时终止和输出限制。当前没有系统级代码沙箱。</li>
        <li>QA 助手使用关键词检索项目知识并加载适用的 Skill，再调用配置的 AI API。资料会发送给该服务，应先去除隐私和凭证；未配置 AI 时，其他测试功能仍可使用。</li>
        <li>PDF 转 Word 不能保证还原字体和复杂版式，页面图片模式仍是图片；扫描件的可编辑文字需要先做 OCR。生产部署还需完成 HTTPS、防火墙、备份与恢复验收。</li>
      </ul>
    </section>
  </main>
</template>

<script setup>
import { ref } from 'vue'

const expanded = ref(['测试资产', '回归与反馈'])
const workflow = [
  { name: '1. 准备项目与环境', description: '配置项目地址、命名环境和变量，整理接口约定与测试数据。' },
  { name: '2. 建立可验证用例', description: '手工编写或从 cURL、OpenAPI 导入草稿，补充边界场景、响应断言与 JSON 结构契约。' },
  { name: '3. 组织与执行回归', description: '检查变量与前置依赖，按顺序运行所选用例或套件，通过定时计划或 CI 重复执行。' },
  { name: '4. 定位与复核问题', description: '查看执行证据、整理缺陷草稿，复跑后对比新增失败和恢复情况。' },
]
const groups = [
  { name: '测试资产', modules: [
    { name: '项目管理', path: '/projects', description: '按项目组织测试资产，维护默认请求 Base URL。' },
    { name: '环境变量', path: '/env', description: '维护项目与命名环境变量，管理员还可维护全局变量。' },
    { name: '接口用例', path: '/cases', description: '分页与跨页批量管理，导入用例文件或接口文档，导出修改后更新；配置断言、契约和响应提取。' },
  ] },
  { name: '回归与反馈', modules: [
    { name: '工作台', path: '/dashboard', description: '查看执行趋势、质量指标与待关注批次；管理员可检查部署与 Worker 状态。' },
    { name: '任务调度', path: '/tasks', description: '维护有序回归套件和定时计划，接入 CI，按原执行范围复跑失败批次。' },
    { name: '测试报告', path: '/reports', description: '查看步骤与断言证据，导出 HTML 报告，对比批次变化并整理缺陷草稿。' },
  ] },
  { name: 'AI 工作区', modules: [
    { name: 'QA 助手', path: '/qa', description: '维护项目知识和测试 Skills，进行多轮问答，核对本轮使用的资料与版本。' },
    { name: '用例输出', path: '/doc-import', description: '从文档或文本生成测试点，经人工核对后转为接口用例草稿。' },
  ] },
  { name: '扩展测试', modules: [
    { name: '测试脚本', path: '/scripts', description: '维护 Python 自动化脚本，管理员可执行并查看输出、结果与耗时。' },
    { name: '协议测试', path: '/protocol', description: '验证 TCP、UDP 和 WebSocket 消息，支持文本及十六进制报文。' },
    { name: '单元测试', path: '/unit-test', description: '维护 pytest 用例，管理员可运行并查看通过、失败、异常与输出统计。' },
  ] },
  { name: '测试工具', modules: [
    { name: '时间戳转换', path: '/test-tools/time', description: '在浏览器本地转换 Unix 秒、毫秒和 ISO 时间，查看本地时区与 UTC。' },
    { name: 'JSON 工具', path: '/test-tools/json', description: '在浏览器本地校验、格式化和压缩 JSON，保留长整数原文。' },
    { name: 'PDF 转 Word', path: '/test-tools/pdf-to-word', description: '上传到平台后端，选择可编辑版式、页面图片或文字提取模式。' },
  ] },
]
const layers = [
  { name: 'Vue 3 · Element Plus', description: '前端以组件组织编辑、执行和报告页面，Pinia 管理登录状态，Vite 构建静态资源。' },
  { name: 'FastAPI · MySQL', description: '提供业务 API 和请求校验，SQLAlchemy 管理测试资产与权限范围，Alembic 跟踪数据库迁移。' },
  { name: 'Celery · Redis', description: '将批量回归交给独立 Worker，逐步保存结果，并按 Cron 计划触发执行。' },
  { name: 'httpx · pytest', description: 'httpx 执行 HTTP 请求并结合断言判断结果；pytest 既运行平台内的单元用例，也验证后端自身的认证、隔离与回归逻辑。' },
  { name: '可追溯的执行证据', description: '批次保存用例定义快照、顺序与环境信息，数据集更新校验版本。复跑与报告对比帮助复核修复效果，AI 输出仍需人工确认。' },
]
</script>

<style scoped>
.about { display: grid; gap: 26px; max-width: 1240px; margin: auto; color: #17263d; }
.overview { padding: 28px; border: 1px solid #d8e6ef; border-radius: 16px; background: linear-gradient(120deg, #edf6fb, #f4f8ff); }
.eyebrow { display: block; margin-bottom: 10px; color: #3d688c; font-size: 13px; }
h1, h2, h3 { margin: 0 0 10px; }
h1 { font-size: clamp(23px, 4vw, 30px); }
h2 { font-size: 18px; }
h3 { font-size: 15px; }
p { margin: 0; color: #52647b; line-height: 1.7; }
.overview-links { display: flex; flex-wrap: wrap; gap: 12px 24px; margin-top: 20px; }
.overview-links a { color: #266799; text-decoration: none; }
.grid, .workflow { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 12px; }
.workflow { list-style: none; margin: 0; padding: 0; }
.card { min-width: 0; padding: 18px; background: white; border: 1px solid #dce5ef; border-radius: 12px; }
.module { color: inherit; text-decoration: none; }
.module h3 { display: flex; justify-content: space-between; gap: 8px; }
.module h3 span { color: #6c87a2; }
.module:hover, .module:focus-visible { border-color: #4685ba; background: #f5faff; }
.module-groups { padding: 0 18px; border: 1px solid #dce5ef; border-radius: 12px; background: white; }
.module-groups :deep(.el-collapse-item__header) { font-size: 15px; font-weight: 600; color: #17263d; }
.module-groups :deep(.el-collapse-item:last-child .el-collapse-item__header),
.module-groups :deep(.el-collapse-item:last-child .el-collapse-item__wrap) { border-bottom: 0; }
.boundaries ul { margin: 0; padding-left: 20px; color: #52647b; line-height: 1.8; }
.boundaries li + li { margin-top: 8px; }
@media (max-width: 600px) { .overview { padding: 20px; } }
</style>

import { expect, test } from '@playwright/test'

const projects = [
  { id: 1, name: '项目 A', base_url: 'https://target-a.invalid' },
  { id: 2, name: '项目 B', base_url: 'https://target-b.invalid' },
]
const template = {
  name: '列表请求', method: 'GET', url: '/items/{{id}}', headers: {}, params: {},
  body_type: 'none', body: '', timeout_s: 10,
  assertions: [{ type: 'status_code', op: 'eq', value: 200 }], enabled: true, sort: 0,
}
const rows = JSON.stringify([{ name: '正常场景', variables: { id: 1 } }])
const savedRows = JSON.stringify([{ name: '已保存场景', variables: { id: 2 } }])

async function openCases(page, { caseCount = 1 } = {}) {
  const state = { expired: false, failListAfterSave: false, saves: [], imports: [], listRequests: [], plans: [], records: [],
    cases: Array.from({ length: caseCount }, (_, index) => ({ ...template, id: 11 + index, project_id: 1,
      sort: index, name: index === 0 ? template.name : `分页用例 ${index}` })) }
  await page.addInitScript(() => {
    localStorage.setItem('qa_token', 'browser-test-token')
    localStorage.setItem('qa_user', JSON.stringify({ id: 1, username: 'browser-tester', is_admin: true }))
  })
  await page.route('**/api/v1/**', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/api/v1', '')
    const method = request.method()
    const respond = (data, status = 200, message = 'ok') => route.fulfill({ status,
      json: { code: status === 200 ? 0 : status, message, data } })
    if (state.expired) return respond(null, 401, '登录已过期，请重新登录')
    if (path === '/auth/me') return respond({ id: 1, username: 'browser-tester', is_admin: true })
    if (path === '/projects/1/cases/bulk-delete') {
      const ids = request.postDataJSON().case_ids
      if (state.rejectBulkDelete) return respond(null, 409, '所选用例已变化')
      state.cases = state.cases.filter(row => !ids.includes(row.id))
      return respond({ deleted: ids.length })
    }
    if (path === '/projects/1/cases/export') {
      const ids = request.postDataJSON().case_ids
      return respond({ format: 'qa-platform-cases/v1', cases: state.cases.filter(row => ids.includes(row.id))
        .map(({ project_id, ...row }) => ({ ...row, revision: 'test-revision' })) })
    }
    if (path === '/projects/1/case-imports/file/preview') {
      const payload = request.postDataJSON()
      state.filePreview = payload
      const document = JSON.parse(payload.document)
      return respond({ cases: (document.cases || document).map((row, index) => ({ index, id: row.id,
        case: row, exists: false, warnings: [] })), notices: [] })
    }
    if (path === '/projects/1/case-imports/file') {
      state.fileImport = request.postDataJSON()
      return respond({ created: state.fileImport.mode === 'create' ? 1 : 0,
        updated: state.fileImport.mode === 'update' ? 1 : 0, skipped_existing: 0 })
    }
    if (path === '/projects') return respond(projects)
    if (/^\/cases\/\d+$/.test(path) && method === 'DELETE') {
      state.cases = state.cases.filter(item => item.id !== Number(path.split('/').pop()))
      return respond(null)
    }
    if (/^\/projects\/\d+\/environments$/.test(path)) return respond([])
    if (/^\/cases\/\d+$/.test(path)) {
      return respond(state.cases.find(item => item.id === Number(path.split('/').pop()))
        || { ...template, id: 22, project_id: 2, name: '另一项目用例' })
    }
    if (/^\/projects\/[12]\/cases$/.test(path)) {
      state.listRequests.push(Object.fromEntries(url.searchParams))
      let items = path.includes('/1/') ? state.cases : [{ ...template, id: 22, project_id: 2, name: '另一项目用例' }]
      const keyword = url.searchParams.get('keyword') || ''
      const enabled = url.searchParams.get('enabled')
      items = items.filter(item => `${item.name} ${item.url}`.includes(keyword)
        && (enabled === null || item.enabled === (enabled === 'true')))
      const total = items.length
      const current = Number(url.searchParams.get('page') || 1)
      const size = Number(url.searchParams.get('page_size') || 30)
      return respond({ total, page: current, page_size: size, items: items.slice((current - 1) * size, current * size)
        .map(({ id, project_id, name, method, url, enabled, sort }) => ({ id, project_id, name, method, url, enabled, sort })) })
    }
    if (path === '/projects/1/cases/preflight') {
      const ids = request.postDataJSON().case_ids
      state.plans.push(ids)
      return respond({ environment: { id: null, name: '项目默认', base_url: projects[0].base_url },
        issue_count: 0, dependency_count: 0, steps: ids.map((id, index) => ({ ...state.cases.find(item => item.id === id),
          position: index + 1, issues: [], dependencies: [] })) })
    }
    if (path === '/projects/1/records') return respond({ total: state.records.length, items: state.records })
    if (path === '/projects/1/case-datasets/7') return respond({
      id: 7, name: '保存的参数', template, rows: savedRows, revision: 1, row_count: 1,
    })
    if (path === '/projects/1/case-datasets' && method === 'POST') {
      const payload = request.postDataJSON()
      state.saves.push(payload)
      return respond({ ...payload, id: 8, revision: 1, row_count: 1 })
    }
    if (path === '/projects/1/case-datasets') {
      if (state.failListAfterSave && state.saves.length) return respond(null, 503, '列表暂时不可用')
      return respond([{ id: 7, name: '保存的参数', row_count: 1, revision: 1 }])
    }
    if (path === '/projects/1/case-imports/openapi/preview') {
      state.imports.push(request.postDataJSON())
      return respond({ notices: [], operations: [{ key: 'GET /items', method: 'GET', name: '查询条目',
        path: '/items', url: '/items', expected: '200', exists: false, variables: [], notes: [] }] })
    }
    throw new Error(`浏览器测试出现未配置的 API 请求 ${method} ${path}`)
  })
  await page.goto('/cases')
  await expect(page.locator('.case-link').filter({ hasText: '列表请求' })).toBeVisible()
  await page.locator('.case-link').filter({ hasText: '列表请求' }).click()
  await expect(page.getByRole('button', { name: '扩展场景' })).toBeEnabled()
  return state
}

async function openDataDialog(page) {
  await page.getByRole('button', { name: '扩展场景' }).click()
  await page.getByRole('menuitem', { name: '数据驱动生成' }).click()
  const dialog = page.getByRole('dialog', { name: '数据驱动生成 · 项目 A', exact: true })
  await expect(dialog.getByRole('button', { name: '填入数据模板' })).toBeEnabled()
  return dialog
}

test('关闭数据集弹窗时可取消放弃，并保留输入', async ({ page }) => {
  await openCases(page)
  const dialog = await openDataDialog(page)
  await dialog.getByRole('textbox', { name: '测试数据 JSON' }).fill(rows)
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()
  const confirm = page.getByRole('dialog', { name: '未保存的修改', exact: true })
  await confirm.getByRole('button', { name: '继续编辑' }).click()
  await expect(dialog.getByRole('textbox', { name: '测试数据 JSON' })).toHaveValue(rows)
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()
  await confirm.getByRole('button', { name: '放弃修改' }).click()
  await expect(dialog).not.toBeVisible()
})

test('切换数据集先确认，再恢复保存的模板和数据', async ({ page }) => {
  await openCases(page)
  const dialog = await openDataDialog(page)
  await dialog.getByRole('textbox', { name: '测试数据 JSON' }).fill(rows)
  await dialog.getByText('复用模板与数据', { exact: true }).click()
  await dialog.locator('.el-select__wrapper').click()
  await page.getByRole('option').filter({ hasText: '保存的参数' }).click()
  const confirm = page.getByRole('dialog', { name: '未保存的修改', exact: true })
  await confirm.getByRole('button', { name: '继续编辑' }).click()
  await expect(dialog.getByRole('textbox', { name: '测试数据 JSON' })).toHaveValue(rows)
  await dialog.locator('.el-select__wrapper').click()
  await page.getByRole('option').filter({ hasText: '保存的参数' }).click()
  await confirm.getByRole('button', { name: '放弃修改' }).click()
  await expect(dialog.getByRole('textbox', { name: '测试数据 JSON' })).toHaveValue(savedRows)
  await expect(dialog.getByText('有未保存修改', { exact: true })).not.toBeVisible()
})

test('保存成功后列表刷新失败仍保留保存状态', async ({ page }) => {
  const state = await openCases(page)
  state.failListAfterSave = true
  const dialog = await openDataDialog(page)
  await dialog.getByRole('textbox', { name: '测试数据 JSON' }).fill(rows)
  await dialog.getByText('复用模板与数据', { exact: true }).click()
  await dialog.getByRole('textbox', { name: '数据集名称' }).fill('新数据集')
  await dialog.getByRole('button', { name: '另存为新数据集' }).click()
  await expect(page.getByText('数据集已保存，版本 1', { exact: true })).toBeVisible()
  await expect(dialog.getByText('数据集列表刷新失败，请点击刷新列表重试。')).toBeVisible()
  await expect(dialog.getByText('有未保存修改', { exact: true })).not.toBeVisible()
  expect(state.saves).toHaveLength(1)
})

test('切换项目时保护未保存用例并刷新执行目标', async ({ page }) => {
  await openCases(page)
  const urlInput = page.getByPlaceholder('接口路径或完整 URL，支持 {{变量}}')
  await urlInput.fill('/changed-draft')
  const projectSelect = page.locator('.left-head .el-select__wrapper').first()
  await projectSelect.click()
  await page.getByRole('option', { name: '项目 B', exact: true }).click()
  const confirm = page.getByRole('dialog', { name: '未保存的修改', exact: true })
  await confirm.getByRole('button', { name: '继续编辑' }).click()
  await expect(urlInput).toHaveValue('/changed-draft')
  await projectSelect.click()
  await page.getByRole('option', { name: '项目 B', exact: true }).click()
  await confirm.getByRole('button', { name: '放弃修改' }).click()
  await expect(page.locator('.case-link').filter({ hasText: '另一项目用例' })).toBeVisible()
  await expect(page.locator('.execution-context')).toContainText('https://target-b.invalid')
})

test('cURL 导入在预览后填入未保存草稿', async ({ page }) => {
  await openCases(page)
  await page.getByRole('button', { name: '导入', exact: true }).click()
  await page.getByRole('menuitem', { name: 'cURL 请求' }).click()
  const dialog = page.getByRole('dialog', { name: '从 cURL 导入请求', exact: true })
  await dialog.getByRole('textbox').fill("curl 'https://target-a.invalid/items?limit=2' -H 'Accept: application/json'")
  await dialog.getByRole('button', { name: '解析请求' }).click()
  await expect(dialog.getByText('https://target-a.invalid/items?limit=2', { exact: true })).toBeVisible()
  await dialog.getByRole('button', { name: '填入草稿' }).click()
  await expect(dialog).not.toBeVisible()
  await expect(page.getByPlaceholder('接口路径或完整 URL，支持 {{变量}}')).toHaveValue(/\/items\?limit=2$/)
  await expect(page.getByText('有未保存修改', { exact: true })).toBeVisible()
})

test('修改 OpenAPI 文档后清空旧预览和旧选择', async ({ page }) => {
  const state = await openCases(page)
  await page.getByRole('button', { name: '导入', exact: true }).click()
  await page.getByRole('menuitem', { name: 'OpenAPI 文档' }).click()
  const dialog = page.getByRole('dialog', { name: 'OpenAPI 导入 · 项目 A', exact: true })
  const input = dialog.getByRole('textbox', { name: 'OpenAPI JSON' })
  await input.fill('{"openapi":"3.1.0","paths":{"/items":{"get":{}}}}')
  await dialog.getByRole('button', { name: '预览接口' }).click()
  await expect(dialog.getByText('查询条目', { exact: true })).toBeVisible()
  await dialog.getByRole('button', { name: '勾选当前列表' }).click()
  await expect(dialog.getByRole('button', { name: '导入 1 个草稿' })).toBeEnabled()
  await input.fill('{"openapi":"3.1.0","paths":{}}')
  await expect(dialog.getByText('查询条目', { exact: true })).not.toBeVisible()
  await expect(dialog.getByRole('button', { name: '导入 0 个草稿' })).toBeDisabled()
  expect(state.imports).toHaveLength(1)
})

test('登录失效后清除凭证并回到登录页', async ({ page }) => {
  const state = await openCases(page)
  state.expired = true
  await page.reload()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByPlaceholder('用户名')).toBeVisible()
  expect(await page.evaluate(() => localStorage.getItem('qa_token'))).toBeNull()
})

test('跨页选择保留顺序，全选和取消只影响本页', async ({ page }) => {
  const state = await openCases(page, { caseCount: 35 })
  await page.getByRole('button', { name: '批量管理' }).click()
  await page.getByRole('menuitem', { name: '选择用例', exact: true }).click()
  await page.locator('.case-item').filter({ hasText: '列表请求' }).locator('.el-checkbox').click()
  await page.locator('.case-pagination .btn-next').click()
  await page.locator('.case-item').filter({ hasText: '分页用例 30' }).locator('.el-checkbox').click()
  await expect(page.getByText('已选 2 条', { exact: true })).toBeVisible()
  await page.locator('.case-pagination .btn-prev').click()
  await expect(page.getByRole('checkbox', { name: '选择 列表请求', exact: true })).toBeChecked()
  await page.getByRole('button', { name: '执行所选', exact: true }).click()
  const confirm = page.getByRole('dialog', { name: '执行所选 · 2 条用例', exact: true })
  await expect(confirm).toBeVisible()
  await expect.poll(() => state.plans.at(-1)).toEqual([11, 41])
  await confirm.getByRole('button', { name: '取消', exact: true }).click()
  await page.locator('.selection-summary .el-checkbox').click()
  await expect(page.getByText('已选 31 条', { exact: true })).toBeVisible()
  await page.locator('.selection-summary .el-checkbox').click()
  await expect(page.getByText('已选 1 条', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '清空', exact: true }).click()
  await expect(page.getByText('已选 0 条', { exact: true })).toBeVisible()
  await page.locator('.case-filters .el-select__wrapper').click()
  await page.getByRole('option', { name: '已停用', exact: true }).click()
  await expect(page.getByText('没有符合条件的用例', { exact: true })).toBeVisible()
  expect(state.listRequests.at(-1)).toMatchObject({ page: '1', enabled: 'false' })
})

test('删除用例后可以从项目执行历史查看原记录', async ({ page }) => {
  const state = await openCases(page)
  state.records = [{ id: 77, case_id: 11, case_name: '删除前的历史名称', status: 'success', status_code: 200,
    duration_ms: 10, error_message: '', created_at: '2026-12-21 10:00:00' }]
  await page.getByRole('button', { name: '删除用例', exact: true }).click()
  const confirm = page.getByRole('dialog', { name: '删除用例', exact: true })
  await expect(confirm).toContainText('历史执行记录和报告会保留')
  await confirm.getByRole('button', { name: '确定', exact: true }).click()
  await expect(page.locator('.case-link')).toHaveCount(0)
  await page.getByRole('button', { name: '批量管理' }).click()
  await page.getByRole('menuitem', { name: '项目执行历史', exact: true }).click()
  const history = page.getByRole('dialog', { name: '执行历史 · 项目 A', exact: true })
  await expect(history.getByText('删除前的历史名称', { exact: true })).toBeVisible()
  expect(state.records).toHaveLength(1)
})

async function openCodePage(page, resource, path, itemSelector) {
  const state = { saves: [], runs: [], detailIds: [], failSave: false, failList: false,
    saveGate: null, runGate: null, detailGate: null,
    items: [11, 12].map(id => ({ id, project_id: 1, name: `代码 ${id}`, description: '',
      code: `RESULT = ${id}`, updated_at: '2026-12-21 10:00:00' })) }
  await page.addInitScript(() => {
    localStorage.setItem('qa_token', 'browser-test-token')
    localStorage.setItem('qa_user', JSON.stringify({ id: 1, username: 'browser-tester', is_admin: true }))
  })
  await page.route('**/api/v1/**', async route => {
    const request = route.request()
    const apiPath = new URL(request.url()).pathname.replace('/api/v1', '')
    const respond = (data, status = 200, message = 'ok') => route.fulfill({ status,
      json: { code: status === 200 ? 0 : status, message, data } })
    if (apiPath === '/auth/me') return respond({ id: 1, username: 'browser-tester', is_admin: true })
    if (apiPath === '/projects') return respond(projects)
    if (apiPath === `/projects/1/${resource}`) {
      if (state.failList && state.saves.length) return respond(null, 503, '列表刷新失败')
      return respond(state.items.map(item => ({ id: item.id, name: item.name, updated_at: item.updated_at })))
    }
    const id = Number(apiPath.split('/')[2])
    const item = state.items.find(row => row.id === id)
    if (item && apiPath === `/${resource}/${id}`) {
      if (request.method() === 'PUT') {
        const payload = request.postDataJSON()
        state.saves.push({ ...payload, id })
        await state.saveGate
        if (state.failSave) return respond(null, 503, '保存暂时失败')
        Object.assign(item, payload)
      } else {
        state.detailIds.push(id)
        await state.detailGate
      }
      return respond(item)
    }
    if (item && apiPath === `/${resource}/${id}/run`) {
      state.runs.push({ id, code: item.code })
      await state.runGate
      const result = { status: 'success', passed: 2, failed: 0, errors: 0, skipped: 0, total: 2,
        duration_ms: 5, output: '本次运行输出', message: '' }
      return respond(resource === 'scripts'
        ? { ...result, run_id: 77, created_at: '2026-12-21 10:01:00', result: { ok: true }, error: '' }
        : { result, run: { id: 77, case_id: id, ...result } })
    }
    throw new Error(`代码页测试出现未配置的 API 请求 ${request.method()} ${apiPath}`)
  })
  await page.goto(path)
  await page.locator(itemSelector).filter({ hasText: '代码 11' }).click()
  await expect(page.locator('.code-input textarea')).toHaveValue('RESULT = 11')
  return state
}

for (const [label, resource, path, itemSelector] of [
  ['测试脚本', 'scripts', '/scripts', '.script-item'],
  ['单元测试', 'unit-tests', '/unit-test', '.ut-item'],
]) {
  test(`${label}保存失败后停止执行，保留修改并允许重试`, async ({ page }) => {
    const state = await openCodePage(page, resource, path, itemSelector)
    const code = 'def test_current():\n    assert True\n'
    const editor = page.locator('.code-input textarea')
    const run = page.getByRole('button', { name: '保存并运行', exact: true })
    await editor.fill(code)
    state.failSave = true
    await run.click()
    await expect(page.getByText('保存暂时失败', { exact: true })).toBeVisible()
    await expect(run).toBeEnabled()
    await expect(editor).toHaveValue(code)
    expect(state.items[0].code).toBe('RESULT = 11')
    expect(state.runs).toHaveLength(0)
    state.failSave = false
    await run.click()
    await expect(page.locator('.output-card')).toContainText('本次运行输出')
    await expect(run).toBeEnabled()
    expect(state.saves).toHaveLength(2)
    expect(state.runs).toEqual([{ id: 11, code }])
    if (resource === 'unit-tests') {
      await expect(page.locator('.output-card .green')).toHaveText('2')
      await expect(page.locator('.output-card')).toContainText('合计 2')
    }
  })

  test(`${label}保存和执行期间锁定目标，连续点击只运行一次`, async ({ page }) => {
    const state = await openCodePage(page, resource, path, itemSelector)
    let releaseSave, releaseRun
    state.saveGate = new Promise(resolve => { releaseSave = resolve })
    state.runGate = new Promise(resolve => { releaseRun = resolve })
    const run = page.getByRole('button', { name: '保存并运行', exact: true })
    try {
      await run.dblclick()
      await expect.poll(() => state.saves.length).toBe(1)
      await expect(run).toBeDisabled()
      await expect(page.getByRole('button', { name: '保存', exact: true })).toBeDisabled()
      await expect(page.getByRole('button', { name: '删除', exact: true })).toBeDisabled()
      await expect(page.locator('.code-input textarea')).toBeDisabled()
      await expect(page.locator('.toolbar .el-select__wrapper')).toHaveClass(/is-disabled/)
      if (resource === 'unit-tests') await expect(page.getByRole('button', { name: '试跑草稿' })).toBeDisabled()
      await page.locator(itemSelector).filter({ hasText: '代码 12' }).click()
      expect(state.detailIds).toEqual([11])
      releaseSave()
      await expect.poll(() => state.runs.length).toBe(1)
      await expect(run).toBeDisabled()
      await expect(page.locator('.code-input textarea')).toBeDisabled()
      releaseRun()
      await expect(run).toBeEnabled()
      await expect(page.locator('.code-input textarea')).toBeEnabled()
      expect(state.saves).toHaveLength(1)
      expect(state.runs).toEqual([{ id: 11, code: 'RESULT = 11' }])
    } finally {
      releaseSave()
      releaseRun()
    }
  })

  test(`${label}保存成功后列表刷新失败，仍能执行本次保存的代码`, async ({ page }) => {
    const state = await openCodePage(page, resource, path, itemSelector)
    const code = 'def test_saved():\n    assert 2 == 2\n'
    await page.locator('.code-input textarea').fill(code)
    state.failList = true
    const save = page.getByRole('button', { name: '保存', exact: true })
    await save.click()
    await expect(page.getByText('列表刷新失败', { exact: true })).toBeVisible()
    await expect(save).toBeEnabled()
    expect(state.items[0].code).toBe(code)
    expect(state.runs).toHaveLength(0)
    await page.getByRole('button', { name: '保存并运行', exact: true }).click()
    await expect(page.locator('.output-card')).toContainText('本次运行输出')
    expect(state.runs).toEqual([{ id: 11, code }])
  })

  test(`${label}详情未加载完成时禁止保存，加载后执行所选目标`, async ({ page }) => {
    const state = await openCodePage(page, resource, path, itemSelector)
    let releaseDetail
    state.detailGate = new Promise(resolve => { releaseDetail = resolve })
    const run = page.getByRole('button', { name: '保存并运行', exact: true })
    try {
      await page.locator(itemSelector).filter({ hasText: '代码 12' }).click()
      await expect.poll(() => state.detailIds).toEqual([11, 12])
      await expect(run).toBeDisabled()
      await expect(page.getByRole('button', { name: '保存', exact: true })).toBeDisabled()
      expect(state.saves).toHaveLength(0)
      releaseDetail()
      await expect(page.locator('.code-input textarea')).toHaveValue('RESULT = 12')
      await expect(run).toBeEnabled()
      await run.click()
      await expect(page.locator('.output-card')).toContainText('本次运行输出')
      expect(state.runs).toEqual([{ id: 12, code: 'RESULT = 12' }])
    } finally { releaseDetail() }
  })
}

test('注册提交后显示等待审核，不保存登录凭证或进入平台', async ({ page }) => {
  const submissions = []
  await page.route('**/api/v1/auth/register', async route => {
    submissions.push(route.request().postDataJSON())
    await route.fulfill({ json: { code: 0, message: '申请已提交，请等待管理员审核',
      data: { username: 'new_member', approval_status: 'pending' } } })
  })
  await page.goto('/register')
  await page.getByPlaceholder(/^用户名/).fill('new_member')
  await page.getByPlaceholder(/^密码/).fill('RegistrationTest123')
  await page.getByPlaceholder('确认密码', { exact: true }).fill('RegistrationTest123')
  await page.getByRole('button', { name: '提交注册申请', exact: true }).click()
  await expect(page.getByText('申请已提交', { exact: true })).toBeVisible()
  await expect(page).toHaveURL(/\/register$/)
  expect(await page.evaluate(() => localStorage.getItem('qa_token'))).toBeNull()
  expect(await page.evaluate(() => localStorage.getItem('qa_user'))).toBeNull()
  expect(submissions).toHaveLength(1)
  expect(submissions[0]).not.toHaveProperty('is_admin')
})

test('管理员审核入口支持通过和停用，并刷新正确的账号列表', async ({ page }) => {
  const account = { id: 9, username: 'waiting_member', nickname: '待审核用户', email: '',
    is_admin: false, is_active: true, approval_status: 'pending', version: 0,
    created_at: '2026-12-22 10:00:00', review_note: '' }
  const decisions = []
  await page.addInitScript(() => {
    localStorage.setItem('qa_token', 'administrator-test-token')
    localStorage.setItem('qa_user', JSON.stringify({ id: 1, username: 'administrator', is_admin: true }))
  })
  await page.route('**/api/v1/**', async route => {
    const request = route.request(), url = new URL(request.url())
    const respond = data => route.fulfill({ json: { code: 0, message: 'ok', data } })
    if (url.pathname.endsWith('/auth/me')) return respond({ id: 1, username: 'administrator', is_admin: true })
    if (url.pathname.endsWith('/admin/users/9/review')) {
      const payload = request.postDataJSON()
      decisions.push(payload)
      expect(payload.version).toBe(account.version)
      account.version++
      if (payload.decision === 'approve') account.approval_status = 'approved'
      if (payload.decision === 'suspend') account.is_active = false
      return respond(account)
    }
    if (url.pathname.endsWith('/admin/users')) {
      const status = url.searchParams.get('status')
      const matches = status === 'disabled' ? !account.is_active : account.is_active && account.approval_status === status
      return respond({ total: matches ? 1 : 0, items: matches ? [account] : [] })
    }
    throw new Error(`账号审核测试出现未知请求 ${url.pathname}`)
  })
  await page.goto('/admin/users')
  await expect(page.locator('.el-table').getByText('waiting_member')).toBeVisible()
  await page.getByRole('button', { name: '通过', exact: true }).click()
  const confirm = page.getByRole('dialog', { name: '确认审核', exact: true })
  await expect(confirm).toContainText('管理自己的项目')
  await confirm.getByRole('button', { name: '确定', exact: true }).click()
  await expect(page.locator('.el-table').getByText('waiting_member')).not.toBeVisible()
  await page.locator('.el-radio-button').filter({ hasText: /^已通过$/ }).click()
  await expect(page.locator('.el-table').getByText('waiting_member')).toBeVisible()
  await page.getByRole('button', { name: '停用', exact: true }).click()
  await expect(confirm).toContainText('登录凭证也将立即失效')
  await confirm.getByRole('button', { name: '确定', exact: true }).click()
  await page.locator('.el-radio-button').filter({ hasText: /^已停用$/ }).click()
  await expect(page.locator('.el-table').getByText('waiting_member')).toBeVisible()
  expect(decisions.map(item => item.decision)).toEqual(['approve', 'suspend'])
})


test('跨页全选后删除，失败保留选择，成功保留项目历史', async ({ page }) => {
  const state = await openCases(page, { caseCount: 31 })
  state.records = [{ id: 7, case_name: '已保存执行证据', status: 'failed', created_at: '', duration_ms: 1 }]
  await page.getByRole('button', { name: '批量管理' }).click()
  await page.getByRole('menuitem', { name: '选择用例' }).click()
  await page.getByRole('button', { name: '选择全部筛选结果' }).click()
  await expect(page.getByText('已选 31 条', { exact: true })).toBeVisible()
  state.rejectBulkDelete = true
  await page.getByRole('button', { name: '删除所选', exact: true }).click()
  await page.getByRole('dialog', { name: '批量删除用例' }).getByRole('button', { name: '确定', exact: true }).click()
  await expect(page.getByText('所选用例已变化', { exact: true })).toBeVisible()
  await expect(page.getByText('已选 31 条', { exact: true })).toBeVisible()
  state.rejectBulkDelete = false
  await page.getByRole('button', { name: '删除所选', exact: true }).click()
  await page.getByRole('dialog', { name: '批量删除用例' }).getByRole('button', { name: '确定', exact: true }).click()
  await expect(page.locator('.case-link')).toHaveCount(0)
  expect(state.records).toHaveLength(1)
})

test('用例导入修改内容后清空旧预览，确认后才提交', async ({ page }) => {
  const state = await openCases(page)
  await page.getByRole('button', { name: '导入', exact: true }).click()
  await page.getByRole('menuitem', { name: '用例文件（JSON / CSV / Markdown）' }).click()
  const dialog = page.getByRole('dialog', { name: '用例文件导入 · 项目 A', exact: true })
  const content = JSON.stringify([{ ...template, name: '负向参数', assertions: [{ type: 'status_code', value: 422 }] }])
  await dialog.getByRole('textbox', { name: '用例文件内容' }).fill(content)
  await dialog.getByRole('button', { name: '预览用例' }).click()
  await dialog.getByRole('button', { name: '勾选可导入项' }).click()
  await expect(dialog.getByRole('button', { name: '导入草稿 1 条' })).toBeEnabled()
  await dialog.getByRole('textbox', { name: '用例文件内容' }).fill(content.replace('负向参数', '已修正参数'))
  await expect(dialog.getByRole('button', { name: '导入草稿 0 条' })).toBeDisabled()
  expect(state.fileImport).toBeUndefined()
  await dialog.getByRole('button', { name: '预览用例' }).click()
  await dialog.getByRole('button', { name: '勾选可导入项' }).click()
  await dialog.getByRole('button', { name: '导入草稿 1 条' }).click()
  await expect(dialog).not.toBeVisible()
  expect(JSON.parse(state.fileImport.document)[0].name).toBe('已修正参数')
  expect(state.fileImport.selected).toEqual([0])
})

test('导出所选后按校验值更新，更新需再次确认', async ({ page }) => {
  const state = await openCases(page)
  await page.getByRole('button', { name: '批量管理' }).click()
  await page.getByRole('menuitem', { name: '选择用例' }).click()
  await page.locator('.selection-summary .el-checkbox').click()
  const downloadEvent = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出所选', exact: true }).click()
  const download = await downloadEvent
  const stream = await download.createReadStream()
  const chunks = []
  for await (const chunk of stream) chunks.push(chunk)
  const document = JSON.parse(Buffer.concat(chunks).toString('utf8'))
  expect(document.cases[0].revision).toBe('test-revision')
  document.cases[0].assertions[0].value = 422
  await page.getByRole('button', { name: '导入', exact: true }).click()
  await page.getByRole('menuitem', { name: '用例文件（JSON / CSV / Markdown）' }).click()
  const dialog = page.getByRole('dialog', { name: '用例文件导入 · 项目 A', exact: true })
  await dialog.getByRole('textbox', { name: '用例文件内容' }).fill(JSON.stringify(document))
  await dialog.getByText('按导出文件的 ID 和校验值更新现有用例', { exact: true }).click()
  await dialog.getByRole('button', { name: '预览用例' }).click()
  await dialog.getByRole('button', { name: '勾选可导入项' }).click()
  await dialog.getByRole('button', { name: '更新并停用 1 条' }).click()
  expect(state.fileImport).toBeUndefined()
  await page.getByRole('dialog', { name: '确认更新', exact: true }).getByRole('button', { name: '确定', exact: true }).click()
  await expect(dialog).not.toBeVisible()
  expect(state.fileImport.mode).toBe('update')
})

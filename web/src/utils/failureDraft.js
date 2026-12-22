const STATUS_LABELS = { success: '通过', failed: '失败', error: '异常' }
const ERROR_LABELS = {
  assertion: '断言失败', missing_assertion: '无断言', timeout: '请求超时',
  configuration: '配置错误', request: '请求异常',
}
const ASSERTION_LABELS = {
  status_code: '状态码', json: 'JSON 字段', header: '响应头',
  body: '响应正文', duration: '耗时', extract: '变量提取',
}
const HTTP_METHODS = new Set(['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])

export const isIssueResult = (row) => row?.status === 'failed' || row?.status === 'error'
const labelOf = (labels, key) => typeof key === 'string' && Object.hasOwn(labels, key) ? labels[key] : ''
export const resultStatus = (row) =>
  labelOf(ERROR_LABELS, row?.error_kind) || labelOf(STATUS_LABELS, row?.status) || '未知'

function text(value) {
  return String(value ?? '').replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, 180)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/[\\`*_\[\]#|~]/g, '\\$&')
}

function httpCode(value) {
  if (typeof value !== 'string' && typeof value !== 'number') return null
  return /^\d{3}$/.test(String(value)) && Number(value) >= 100 && Number(value) <= 599 ? Number(value) : null
}

function failureSummary(row) {
  const failures = (row.assertions || []).filter(assertion => assertion?.passed === false)
  const byType = new Map()
  for (const assertion of failures) {
    const label = labelOf(ASSERTION_LABELS, assertion.type) || '其他断言'
    byType.set(label, (byType.get(label) || 0) + 1)
  }
  const assertions = [...byType].map(([type, count]) => `${type} ${count} 条`)
  const statusMismatch = failures.find(assertion => assertion.type === 'status_code' && assertion.op === 'eq'
    && httpCode(assertion.expected) !== null && httpCode(assertion.actual) !== null)
  const statusDetail = statusMismatch ? `期望 HTTP ${httpCode(statusMismatch.expected)}，实际 HTTP ${httpCode(statusMismatch.actual)}` : ''
  const code = httpCode(row.status_code)
  const method = row.request?.method
  return [
    resultStatus(row),
    HTTP_METHODS.has(method) ? method : '',
    code !== null && !statusDetail ? `HTTP ${code}` : '',
    Number.isFinite(row.duration_ms) && row.duration_ms >= 0 ? `${row.duration_ms} ms` : '',
    statusDetail,
    assertions.length ? `未通过项：${assertions.join('、')}` : '',
  ].filter(Boolean).join(' · ')
}

function describeBatch(batch) {
  if (!batch) return []
  const counts = Number.isInteger(batch.done) && Number.isInteger(batch.total) ? `${batch.done}/${batch.total} 条已记录` : ''
  return [
    `- 执行批次：#${text(batch.id)}`,
    counts ? `- 批次进度：${counts}` : '',
    batch.status === 'error' ? '- 批次状态：任务异常' : '',
  ].filter(Boolean)
}

export function buildFailureDraft({ projectName, batch, result, recordId }) {
  const rows = result ? [result] : (batch?.results || []).filter(isIssueResult)
  const title = result ? text(result.case_name) || '接口用例' : text(batch?.name) || '回归批次'
  const environmentName = text((batch?.environment || result?.response?.environment)?.name)
  const time = text(batch?.finished_at || batch?.created_at || result?.created_at)
  return [
    `# ${title} · ${result ? resultStatus(result) : '失败排查'}`,
    '',
    `- 项目：${text(projectName) || '待补充'}`,
    `- 环境：${environmentName || '待补充'}`,
    ...describeBatch(batch),
    ...(recordId ? [`- 执行记录：#${text(recordId)}`] : []),
    ...(!recordId && !batch ? ['- 执行方式：草稿试跑'] : []),
    ...(time ? [`- 执行时间：${time}`] : []),
    '',
    '## 实际结果',
    '',
    ...(rows.length ? rows.map(row => {
      const name = text(row.case_name) || '接口用例'
      const id = Number.isSafeInteger(row.case_id) ? `（用例 #${row.case_id}）` : ''
      return `- ${name}${id}：${failureSummary(row)}`
    }) : ['- 当前批次没有已记录的失败用例，请查看任务详情确认中断原因。']),
    '',
    '## 复现步骤',
    '',
    '1. 写明接口路径、所需前置条件及测试数据。',
    '2. 补充操作步骤和复现频率。',
    '',
    '## 预期结果',
    '',
    '填写应返回的状态码或业务结果。',
    '',
  ].join('\n')
}

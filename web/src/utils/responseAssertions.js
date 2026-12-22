const FIXED_HEADERS = new Set([
  'allow', 'cache-control', 'content-encoding', 'content-language', 'content-type', 'vary',
])
const SIMPLE_KEY = /^[A-Za-z0-9_-]+$/

function hasJson(response) {
  return response.json_available ?? (response.json != null)
}

export function formatResponseBody(response) {
  if (response && hasJson(response)) return JSON.stringify(response.json, null, 2)
  return response?.body || '(空)'
}

function addJsonFields(candidates, root) {
  const stack = [{ value: root, path: '$' }]
  while (stack.length) {
    const { value, path } = stack.pop()
    const array = Array.isArray(value)
    const container = value !== null && typeof value === 'object'
    const unsafeNumber = typeof value === 'number' && Number.isInteger(value) && !Number.isSafeInteger(value)
    const longText = typeof value === 'string' && value.length > 250
    if (!container || path !== '$') {
      const display = array ? `数组（${value.length} 项）` : container ? '对象' : unsafeNumber ? '超出安全范围的整数' : JSON.stringify(value)
      candidates.push({
        type: 'json', path, label: path, display,
        value: container || unsafeNumber || longText ? undefined : value,
        exists: value !== null,
        canExtract: !container && value !== null,
      })
    }
    if (!container) continue
    for (const [key, item] of Object.entries(value).reverse()) {
      const step = array ? `[${key}]` : SIMPLE_KEY.test(key) ? `.${key}` : `[${JSON.stringify(key)}]`
      stack.push({ value: item, path: path + step })
    }
  }
}

export function assertionCandidates(result) {
  const candidates = []
  const status = result?.status_code
  if (!Number.isInteger(status) || status < 100 || status > 599) return candidates
  candidates.push({ type: 'status_code', path: '', label: 'HTTP 状态码', display: String(status), value: status })
  const response = result.response ?? {}
  for (const [name, value] of Object.entries(response.headers ?? {})) {
    const path = name.toLowerCase()
    if (FIXED_HEADERS.has(path) && typeof value === 'string') {
      candidates.push({ type: 'header', path, label: path, display: value, value, exists: true })
    }
  }
  if (hasJson(response)) addJsonFields(candidates, response.json)
  return candidates.map(candidate => ({ ...candidate, key: `${candidate.type}:${candidate.path}` }))
}

export function makeResponseAssertion(candidate, op) {
  return {
    type: candidate.type, path: candidate.path, op,
    value: op === 'exists' ? null : candidate.value,
    desc: '',
  }
}

export function makeResponseExtraction(candidate, name) {
  return {
    type: 'extract', source: 'json', path: candidate.path,
    name: name.trim(), desc: `提取变量 ${name.trim()}`,
  }
}

export function extractionNameError(current, proposed) {
  const names = new Set(current.filter(rule => rule.type === 'extract').map(rule => (rule.name || '').trim()))
  for (const { name } of proposed) {
    if (!name || /[{}\s]/.test(name)) return '请填写变量名，变量名不能含空格或花括号。'
    if (names.has(name)) return `变量名 ${name} 已使用，请填写其他名称。`
    names.add(name)
  }
  return ''
}

function assertionKey(rule) {
  if (rule.type === 'extract') {
    const source = rule.source || 'json'
    const path = source === 'header' ? (rule.path || '').toLowerCase() : (rule.path || '')
    return JSON.stringify([rule.type, source, path, (rule.name || '').trim()])
  }
  const path = rule.type === 'header' ? (rule.path ?? '').toLowerCase() : (rule.path ?? '')
  let value = rule.op === 'exists' || rule.op === 'not_exists' ? null : rule.value
  if (rule.type === 'status_code' && /^\d{3}$/.test(String(value))) value = Number(value)
  return JSON.stringify([rule.type, path, rule.op, value])
}

export function newAssertions(existing, proposed) {
  const keys = new Set(existing.map(assertionKey))
  return proposed.filter(rule => {
    const key = assertionKey(rule)
    if (keys.has(key)) return false
    keys.add(key)
    return true
  })
}

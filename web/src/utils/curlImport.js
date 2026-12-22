const HTTP_METHODS = new Set(['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
const SKIPPED_HEADERS = new Set([
  'authorization', 'proxy-authorization', 'cookie', 'x-api-key', 'api-key', 'x-auth-token',
  'host', 'content-length', 'transfer-encoding',
])
const OPTIONS = new Map([
  ['-X', 'method'], ['--request', 'method'], ['--url', 'url'],
  ['-H', 'header'], ['--header', 'header'],
  ['-d', 'data'], ['--data', 'data'], ['--data-ascii', 'data'],
  ['--data-raw', 'raw'], ['--data-binary', 'data'], ['--json', 'json'],
  ['-b', 'cookie'], ['--cookie', 'cookie'], ['-u', 'authorization'], ['--user', 'authorization'],
  ['-A', 'user-agent'], ['--user-agent', 'user-agent'],
])
const TRANSFER_OPTIONS = new Set([
  '--compressed', '--silent', '--show-error', '--insecure', '--location', '--include', '--verbose',
  '--http1.1', '--http2',
])
const HEADER_NAME = /^[!#$%&'*+.^_`|~0-9a-z-]+$/i
const encoder = new TextEncoder()

function splitCommand(input) {
  const tokens = []
  let quote = ''
  let token = ''
  let started = false
  for (let index = 0; index < input.length; index++) {
    const char = input[index]
    const next = input[index + 1]
    if (char === '\\' && quote !== "'") {
      if (!next) throw new Error('命令末尾有未完成的转义')
      if (next === '\n') { index++; continue }
      if (next === '\r' && input[index + 2] === '\n') { index += 2; continue }
      if (!quote || ['"', '\\', '$', '`'].includes(next)) {
        token += next
        index++
        started = true
        continue
      }
    }
    if (char === quote) {
      quote = ''
    } else if (!quote && (char === "'" || char === '"')) {
      quote = char
      started = true
    } else if (!quote && /\s/.test(char)) {
      if (started) tokens.push(token)
      token = ''
      started = false
    } else {
      if (quote !== "'" && (char === '$' || char === '`')) {
        throw new Error('请将命令中的 Shell 变量及替换表达式展开为文本')
      }
      if (!quote && ('|&;<>^'.includes(char) || (char === '#' && !started))) {
        throw new Error('请粘贴一条 cURL 命令，包含空格或特殊字符的参数需要引号')
      }
      token += char
      started = true
    }
  }
  if (quote) throw new Error('命令中的引号未闭合')
  if (started) tokens.push(token)
  return tokens
}

function parseOptions(args) {
  const entries = []
  const flags = new Set()
  let positional = false
  for (let index = 0; index < args.length; index++) {
    const arg = args[index]
    if (arg === '--' && !positional) { positional = true; continue }
    if (positional || !arg.startsWith('-')) {
      entries.push(['url', arg])
      continue
    }
    const equals = arg.startsWith('--') ? arg.indexOf('=') : -1
    const short = arg.length > 2 && !arg.startsWith('--') && OPTIONS.has(arg.slice(0, 2))
    const flag = equals > 0 ? arg.slice(0, equals) : short ? arg.slice(0, 2) : arg
    if (OPTIONS.has(flag)) {
      const value = equals > 0 ? arg.slice(equals + 1) : short ? arg.slice(2) : args[++index]
      if (value === undefined) throw new Error(`${flag} 缺少参数`)
      entries.push([OPTIONS.get(flag), value])
    } else if (['-G', '--get', '-I', '--head', '-g', '--globoff'].includes(arg)) {
      flags.add(arg)
    } else if (/^-[GgIsSkiLv]+$/.test(arg)) {
      for (const option of arg.slice(1)) flags.add('GgI'.includes(option) ? '-' + option : 'ignored')
    } else if (TRANSFER_OPTIONS.has(arg)) {
      flags.add('ignored')
    } else {
      const name = /^-{1,2}[\w.-]+$/.test(flag) ? flag : '未知选项'
      throw new Error(`暂不支持 ${name}，请保留请求 URL、方法、头和正文后重试`)
    }
  }
  return { entries, flags }
}

function readHttpUrl(value) {
  try {
    if (!/^https?:\/\/[^/?#\s]/i.test(value) || /[\r\n\u0000\\]/.test(value)) throw new Error()
    const url = new URL(value)
    if (!url.hostname || url.username || url.password) throw new Error()
    return url
  } catch {
    throw new Error('请输入有效的 HTTP(S) URL，身份认证请使用请求头或环境变量')
  }
}

export function parseCurl(input) {
  if (encoder.encode(input).length > 131072) throw new Error('cURL 文本最多 128 KiB')
  if (input.includes('\u0000')) throw new Error('cURL 文本含有无效字符')
  const [command, ...args] = splitCommand(input)
  if (!/^curl(?:\.exe)?$/i.test(command || '')) throw new Error('命令应以 curl 或 curl.exe 开头')
  const { entries, flags } = parseOptions(args)
  const values = (type) => entries.filter(([key]) => key === type).map(([, value]) => value)
  const urls = values('url')
  if (urls.length !== 1) throw new Error('每次导入需要且只支持一个 URL')
  const url = readHttpUrl(urls[0])
  const address = urls[0].replace(/^https?:\/\/[^/?#]+/i, '').split('#', 1)[0]
  if (!flags.has('-g') && !flags.has('--globoff') && /[{}\[\]]/.test(address)) {
    throw new Error('暂不支持 cURL URL 范围展开，请提供单个请求 URL')
  }
  url.hash = ''

  const headers = new Map()
  const skipped = new Set()
  for (const [type, value] of entries) {
    if (type === 'cookie' || type === 'authorization') { skipped.add(type); continue }
    if (type !== 'header' && type !== 'user-agent') continue
    const separator = value.indexOf(':')
    const key = type === 'user-agent' ? type : value.slice(0, separator).trim().toLowerCase()
    const content = type === 'user-agent' ? value : value.slice(separator + 1).trim()
    if ((type === 'header' && separator < 1) || !HEADER_NAME.test(key) || /[^\x20-\x7e\t]/.test(content)) {
      throw new Error('请求头应写成单行的“名称: 值”，值请使用 ASCII 文本')
    }
    if (SKIPPED_HEADERS.has(key)) { skipped.add(key); continue }
    if (!content || headers.has(key)) throw new Error(`请求头 ${key} 为空或重复，请整理后重试`)
    headers.set(key, content)
  }

  const data = entries.filter(([type]) => ['data', 'raw', 'json'].includes(type))
  const json = data.some(([type]) => type === 'json')
  const asQuery = flags.has('-G') || flags.has('--get')
  const head = flags.has('-I') || flags.has('--head')
  if (data.some(([type, value]) => type !== 'raw' && value.startsWith('@'))) {
    throw new Error('请将请求体文件的内容粘贴为文本参数')
  }
  if (json && (asQuery || data.some(([type]) => type !== 'json'))) throw new Error('--json 请作为独立的请求体使用')
  if (head && data.length && !asQuery) throw new Error('HEAD 请求体暂不支持，可使用 -G 生成查询串')
  const method = (values('method').at(-1) ?? (head ? 'HEAD' : data.length && !asQuery ? 'POST' : 'GET')).toUpperCase()
  if (!HTTP_METHODS.has(method)) throw new Error('请求方法需为 GET、POST、PUT、DELETE、PATCH、HEAD 或 OPTIONS')
  const content = data.map(([, value]) => value).join(json ? '' : '&')
  if (asQuery && content) url.search += (url.search ? '&' : '?') + content
  if (data.length && !asQuery && !headers.has('content-type')) {
    headers.set('content-type', json ? 'application/json' : 'application/x-www-form-urlencoded')
  }
  if (json && !headers.has('accept')) headers.set('accept', 'application/json')
  const body = asQuery ? '' : content
  if (encoder.encode(body).length > 65535) throw new Error('请求体超出用例存储上限 65535 字节')
  const notices = []
  if (skipped.size) notices.push(`已略过请求头：${[...skipped].join('、')}。鉴权信息可在编辑器中用环境变量补充。`)
  if (flags.has('ignored')) notices.push('cURL 的传输和输出选项未写入用例，例如重定向、压缩或详细输出。')
  return {
    method, url: url.href, headers: Object.fromEntries(headers), body, body_type: data.length && !asQuery ? 'raw' : 'none',
    notices,
  }
}

export function relativeCurlUrl(fullUrl, baseUrl) {
  const source = readHttpUrl(fullUrl)
  const base = readHttpUrl(baseUrl)
  if (base.search || base.hash) throw new Error('执行目标的 Base URL 需要使用不含查询串或片段的地址')
  const prefix = base.pathname.replace(/\/+$/, '')
  const path = prefix && (source.pathname === prefix || source.pathname.startsWith(prefix + '/'))
    ? source.pathname.slice(prefix.length) || '/'
    : source.pathname
  if (path.startsWith('//')) throw new Error('转换后的请求路径不能以 // 开头')
  return path + source.search
}

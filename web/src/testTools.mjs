export function convertTime(input, mode) {
  const value = input.trim()
  if (!value) throw new Error('请输入待转换的时间')
  let milliseconds
  if (mode === 'iso') {
    const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::(\d{2})(\.\d{1,3})?)?(Z|[+-]\d{2}:\d{2})$/.exec(value)
    const calendar = match && new Date(match[1] + 'T00:00:00Z')
    if (!match || !Number.isFinite(calendar.getTime()) || calendar.toISOString().slice(0, 10) !== match[1]
      || Number(match[2]) > 23 || Number(match[3]) > 59 || Number(match[4] || 0) > 59) {
      throw new Error('请输入有效的 ISO 时间，例如 2026-12-08T09:30:00+08:00')
    }
    milliseconds = Date.parse(value)
  } else {
    if (!/^-?\d+$/.test(value)) throw new Error('时间戳须为整数')
    milliseconds = Number(value) * (mode === 'seconds' ? 1000 : 1)
  }
  const date = new Date(milliseconds)
  if (!Number.isSafeInteger(milliseconds) || !Number.isFinite(date.getTime())) throw new Error('时间超出有效范围')
  return { date, milliseconds, seconds: Math.floor(milliseconds / 1000) }
}

export function formatJson(input, indentation = 0) {
  JSON.parse(input)
  const tokens = input.match(/"(?:\\.|[^"\\])*"|[\[\]{},:]|[^\s"\[\]{},:]+/g)
  if (!indentation) return tokens.join('')
  let depth = 0
  let output = ''
  const line = () => '\n' + ' '.repeat(depth * indentation)
  for (const [index, token] of tokens.entries()) {
    const previous = tokens[index - 1]
    const next = tokens[index + 1]
    if (token === '{' || token === '[') {
      depth++
      if (depth > 100) throw new RangeError('JSON 嵌套超过 100 层，请使用压缩或校验')
      output += token + (next === '}' || next === ']' ? '' : line())
    } else if (token === '}' || token === ']') {
      depth--
      output += (previous === '{' || previous === '[' ? '' : line()) + token
    } else if (token === ',') output += token + line()
    else if (token === ':') output += ': '
    else output += token
  }
  return output
}

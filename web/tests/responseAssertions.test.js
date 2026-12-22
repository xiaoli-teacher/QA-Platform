import assert from 'node:assert/strict'
import test from 'node:test'
import {
  assertionCandidates, extractionNameError, formatResponseBody, makeResponseAssertion, makeResponseExtraction, newAssertions,
} from '../src/utils/responseAssertions.js'

test('builds reusable rules with truthful JSON paths and typed observed values', () => {
  const result = {
    status_code: 200,
    response: {
      headers: { 'Content-Type': 'application/json', 'Set-Cookie': 'local-session' },
      json: { 'meta.data': { '有效': false, '': null }, items: [{ total: 0 }], large: 9007199254740992 },
      json_available: true,
    },
  }
  const entries = new Map(assertionCandidates(result).map(row => [row.key, row]))
  assert.equal(entries.get('status_code:').value, 200)
  assert.equal(entries.get('header:content-type').value, 'application/json')
  assert.ok(!entries.has('header:set-cookie'))
  const boolean = makeResponseAssertion(entries.get('json:$["meta.data"]["有效"]'), 'eq')
  assert.deepEqual(boolean, { type: 'json', path: '$["meta.data"]["有效"]', op: 'eq', value: false, desc: '' })
  assert.equal(entries.get('json:$["meta.data"][""]').value, null)
  assert.equal(entries.get('json:$.items[0].total').value, 0)
  assert.equal(entries.get('json:$.large').value, undefined)
  assert.equal(entries.get('json:$.large').exists, true)
  assert.deepEqual(makeResponseAssertion(entries.get('json:$.items'), 'exists'),
    { type: 'json', path: '$.items', op: 'exists', value: null, desc: '' })
})

test('distinguishes a real JSON null from a text or unavailable response', () => {
  assert.equal(formatResponseBody({ json: false, body: 'fallback' }), 'false')
  assert.equal(formatResponseBody({ json: 0, body: 'fallback' }), '0')
  const result = { status_code: 200, response: { json: null, json_available: true, body: 'null' } }
  assert.equal(formatResponseBody(result.response), 'null')
  assert.equal(assertionCandidates(result).find(row => row.path === '$').value, null)
  result.response.json_available = false
  assert.equal(assertionCandidates(result).length, 1)
  assert.deepEqual(assertionCandidates({ status: 'error' }), [])
})

test('skips rules already in the editor and preserves a different expected value', () => {
  const existing = [{ type: 'status_code', value: '200', op: 'eq' }]
  const proposed = [
    { type: 'status_code', value: 200, path: '', op: 'eq' },
    { type: 'status_code', value: 404, path: '', op: 'eq' },
    { type: 'status_code', value: 404, path: '', op: 'eq' },
  ]
  assert.deepEqual(newAssertions(existing, proposed), [proposed[1]])
})

test('creates a path-based variable rule without freezing the observed value', () => {
  const candidates = assertionCandidates({ status_code: 200, response: { json: { 'item.id': 42, missing: null } } })
  const field = candidates.find(row => row.path === '$["item.id"]')
  assert.equal(field.canExtract, true)
  assert.equal(candidates.find(row => row.path === '$.missing').canExtract, false)
  const rule = makeResponseExtraction(field, ' item_id ')
  assert.deepEqual(rule, {
    type: 'extract', source: 'json', path: '$["item.id"]', name: 'item_id', desc: '提取变量 item_id',
  })
  assert.equal(extractionNameError([], [rule]), '')
  assert.match(extractionNameError([rule], [rule]), /已使用/)
  assert.match(extractionNameError([], [rule, rule]), /已使用/)
  assert.match(extractionNameError([], [makeResponseExtraction(field, '{{id}}')]), /花括号/)
  const second = makeResponseExtraction(field, 'previous_id')
  assert.deepEqual(newAssertions([rule], [rule, second]), [second])
})

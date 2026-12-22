import assert from 'node:assert/strict'
import test from 'node:test'
import { buildFailureDraft } from '../src/utils/failureDraft.js'

test('batch draft includes only failed rows and projects failure evidence to a summary', () => {
  const markdown = buildFailureDraft({
    projectName: '个人博客',
    batch: {
      id: 30, total: 4, done: 3, status: 'error', environment: { name: '测试站' },
      results: [
        { case_id: 2, case_name: '正常文章列表', status: 'success' },
        {
          case_id: 3, case_name: '文章详情 <tag>', status: 'failed', error_kind: 'assertion',
          status_code: 500, duration_ms: 125,
          request: { method: 'GET', url: 'https://blog.test/posts?token=query-secret', headers: { Authorization: 'header-secret' } },
          response: { body: 'response-secret' },
          error_message: 'runtime-secret',
          assertions: [
            { type: 'status_code', op: 'eq', expected: '200', actual: 500, passed: false },
            { type: 'json', expected: 'expected-secret', actual: 'actual-secret',
              desc: 'description-secret', message: 'assertion-secret', passed: false },
            { type: 'extract', actual: 'extracted-secret', passed: true },
          ],
        },
        { case_id: 4, case_name: '读取分类', status: 'error', error_kind: 'timeout' },
      ],
    },
  })

  assert.match(markdown, /执行批次：#30/)
  assert.match(markdown, /环境：测试站/)
  assert.match(markdown, /3\/4 条已记录/)
  assert.match(markdown, /文章详情 &lt;tag&gt;（用例 #3）.*GET.*125 ms/)
  assert.match(markdown, /期望 HTTP 200，实际 HTTP 500/)
  assert.match(markdown, /未通过项：状态码 1 条、JSON 字段 1 条/)
  assert.match(markdown, /读取分类（用例 #4）：请求超时/)
  assert.doesNotMatch(markdown, /secret|blog\.test|正常文章列表/)
})

test('a single-case draft stays scoped and distinguishes recorded runs from trials', () => {
  const result = {
    case_id: 7, case_name: '分类列表', status: 'error', error_kind: 'configuration',
    response: { environment: { name: '预发' } },
  }
  const draft = buildFailureDraft({ projectName: '博客', result })
  const recorded = buildFailureDraft({ projectName: '博客', result, recordId: 54 })
  const fromBatch = buildFailureDraft({
    projectName: '博客', result,
    batch: { id: 8, results: [result, { case_id: 9, case_name: '另一条失败', status: 'failed' }] },
  })
  assert.match(draft, /草稿试跑/)
  assert.match(recorded, /执行记录：#54/)
  assert.match(recorded, /配置错误/)
  assert.match(fromBatch, /执行批次：#8/)
  assert.doesNotMatch(fromBatch, /另一条失败|草稿试跑/)
})

test('an interrupted batch can be described even before any result is recorded', () => {
  const markdown = buildFailureDraft({ batch: { id: 1, total: 2, done: 0, status: 'error', results: [] } })
  assert.match(markdown, /0\/2 条已记录/)
  assert.match(markdown, /任务异常/)
  assert.match(markdown, /没有已记录的失败用例/)
})

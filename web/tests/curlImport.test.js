import assert from 'node:assert/strict'
import test from 'node:test'
import { parseCurl, relativeCurlUrl } from '../src/utils/curlImport.js'

test('parses browser-style cURL, keeps query and body, and skips session headers', () => {
  const command = [
    "curl 'https://example.test/api/items?tag=a&tag=b#section'",
    "-H 'Content-Type: application/json' -H 'Authorization: Bearer QA_TEST_TOKEN'",
    "-H 'Cookie: session=QA_TEST_SESSION' -H 'Content-Length: 11'",
    "--data-raw '{\"name\":\"example\"}' --compressed",
  ].join(' \\\r\n  ')
  const result = parseCurl(command)
  assert.equal(result.method, 'POST')
  assert.equal(result.url, 'https://example.test/api/items?tag=a&tag=b')
  assert.equal(result.body_type, 'raw')
  assert.equal(result.body, '{"name":"example"}')
  assert.deepEqual(result.headers, { 'content-type': 'application/json' })
  assert.match(result.notices[0], /authorization、cookie、content-length/)
  assert.doesNotMatch(JSON.stringify(result), /QA_TEST_TOKEN|QA_TEST_SESSION/)
  assert.equal(result.notices.length, 2)
})

test('understands HEAD with query data, compact flags and literal data-raw', () => {
  const head = parseCurl("curl.exe -IG --url=https://example.test/items?old=1 -dtag=a")
  assert.equal(head.method, 'HEAD')
  assert.equal(head.url, 'https://example.test/items?old=1&tag=a')
  assert.equal(head.body_type, 'none')
  const post = parseCurl("curl https://example.test/items --data-raw '@note' -d 'count=2'")
  assert.equal(post.body, '@note&count=2')
  assert.equal(post.headers['content-type'], 'application/x-www-form-urlencoded')
  const json = parseCurl("curl https://example.test/items --json '{\"x\":1}'")
  assert.equal(json.headers.accept, 'application/json')
  assert.equal(json.body, '{"x":1}')
})

test('switches to a target base path while retaining the original query', () => {
  const source = 'https://dev.example.test/api/items?tag=a&tag=b'
  assert.equal(relativeCurlUrl(source, 'https://qa.example.test/api/'), '/items?tag=a&tag=b')
  assert.equal(relativeCurlUrl(source, 'https://qa.example.test/v2'), '/api/items?tag=a&tag=b')
  assert.throws(() => relativeCurlUrl(source, 'https://qa.example.test/v2?x=1'), /Base URL/)
})

test('reports unsupported resources and Shell syntax without evaluating them', () => {
  for (const command of [
    "curl https://example.test/items --data-binary @request.json",
    "curl https://example.test/items; other-command",
    "curl \"https://example.test/$ITEM\"",
    "curl https://example.test/items https://example.test/users",
    "curl 'https://example.test/items[1-5]'",
    "curl 'ftp://example.test/items'",
    "curl 'https://user:pw@example.test/items'",
    "curl https://example.test -H 'Accept: json' -H 'accept: text'",
    "curl https://example.test --json",
  ]) {
    assert.throws(() => parseCurl(command), Error, command)
  }
})

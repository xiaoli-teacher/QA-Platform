/** P7 单元测试接口。 */
import request from './request'

export const apiUnitTestCases = (projectId) =>
  request.get(`/projects/${projectId}/unit-tests`)

export const apiUnitTestCase = (id) => request.get(`/unit-tests/${id}`)

export const apiCreateUnitTest = (projectId, payload) =>
  request.post(`/projects/${projectId}/unit-tests`, payload)

export const apiUpdateUnitTest = (id, payload) =>
  request.put(`/unit-tests/${id}`, payload)

export const apiDeleteUnitTest = (id) => request.delete(`/unit-tests/${id}`)

export const apiRunUnitTest = (id) => request.post(`/unit-tests/${id}/run`)

export const apiDebugUnitTest = (payload) => request.post('/unit-tests/debug', payload)

export const apiUnitTestRuns = (id) => request.get(`/unit-tests/${id}/runs`)

export const apiUnitTestRunDetail = (runId) => request.get(`/unit-test-runs/${runId}`)

/** 批量执行（Celery 异步）任务接口。 */
import request from './request'

/** 提交项目用例异步批量执行，返回 batch_run 任务单。 */
const targetOptions = (environmentId) => ({ params: { environment_id: environmentId || undefined } })

export const apiRunAllAsync = (projectId, environmentId) =>
  request.post(`/projects/${projectId}/cases/run-async`, undefined, targetOptions(environmentId))

export const apiRunSelectedAsync = (projectId, caseIds, environmentId) =>
  request.post(`/projects/${projectId}/cases/run-selected`, { case_ids: caseIds }, targetOptions(environmentId))

export const apiCheckExecution = (projectId, caseIds, environmentId) =>
  request.post(`/projects/${projectId}/cases/preflight`, caseIds ? { case_ids: caseIds } : undefined, targetOptions(environmentId))

/** 批量任务列表（分页）。projectId 传空 = 全部项目。 */
export const apiBatchRuns = (projectId, params = {}) =>
  projectId
    ? request.get(`/projects/${projectId}/batch-runs`, { params })
    : request.get('/batch-runs', { params })

/** 轮询单个任务进度（轻量，不含 results）。 */
export const apiBatchRun = (id) => request.get(`/batch-runs/${id}`)

/** 任务详情（含每条用例结果）。 */
export const apiBatchRunDetail = (id) => request.get(`/batch-runs/${id}/detail`)
export const apiReplayBatch = (id) => request.post(`/batch-runs/${id}/replay`, { confirmed: true })

const suitesUrl = (projectId) => `/projects/${projectId}/regression-suites`
export const apiSuites = (projectId) => request.get(suitesUrl(projectId))
export const apiCreateSuite = (projectId, payload) => request.post(suitesUrl(projectId), payload)
export const apiUpdateSuite = (projectId, id, payload) => request.put(`${suitesUrl(projectId)}/${id}`, payload)
export const apiDeleteSuite = (projectId, id) => request.delete(`${suitesUrl(projectId)}/${id}`)
export const apiRunSuite = (projectId, id, environmentId) =>
  request.post(`${suitesUrl(projectId)}/${id}/run`, undefined, targetOptions(environmentId))

// ---------- 定时回归计划 ----------
export const apiSchedules = (projectId) =>
  request.get(`/projects/${projectId}/schedules`)

export const apiCreateSchedule = (projectId, payload) =>
  request.post(`/projects/${projectId}/schedules`, payload)

export const apiUpdateSchedule = (id, payload) => request.put(`/schedules/${id}`, payload)

export const apiDeleteSchedule = (id) => request.delete(`/schedules/${id}`)

/** 不等到点，立即按计划触发一次。 */
export const apiRunScheduleNow = (id) => request.post(`/schedules/${id}/run-now`)

/** 项目 / 用例 / 执行相关接口。 */
import request from './request'

// ---------- 项目 ----------
export const apiProjects = (keyword = '') =>
  request.get('/projects', { params: keyword ? { keyword } : {} })

export const apiCreateProject = (payload) => request.post('/projects', payload)

export const apiUpdateProject = (id, payload) => request.put(`/projects/${id}`, payload)

export const apiDeleteProject = (id) => request.delete(`/projects/${id}`)

// ---------- 用例 ----------
export const apiCasePage = (projectId, params) => request.get(`/projects/${projectId}/cases`, { params })
export const apiCaseOptions = (projectId) => request.get(`/projects/${projectId}/cases`, { params: { summary: true } })

export const apiCaseDetail = (id) => request.get(`/cases/${id}`)

export const apiDuplicateCase = (id) => request.post(`/cases/${id}/duplicate`)

export const apiCreateCase = (projectId, payload) =>
  request.post(`/projects/${projectId}/cases`, payload)

export const apiUpdateCase = (id, payload) => request.put(`/cases/${id}`, payload)

export const apiDeleteCase = (id) => request.delete(`/cases/${id}`)
export const apiDeleteSelectedCases = (projectId, caseIds) =>
  request.post(`/projects/${projectId}/cases/bulk-delete`, { case_ids: caseIds })
export const apiExportCases = (projectId, caseIds) =>
  request.post(`/projects/${projectId}/cases/export`, { case_ids: caseIds })
export const apiPreviewCaseFile = (projectId, payload) =>
  request.post(`/projects/${projectId}/case-imports/file/preview`, payload)
export const apiImportCaseFile = (projectId, payload) =>
  request.post(`/projects/${projectId}/case-imports/file`, payload)

export const apiSetSelectedCasesEnabled = (projectId, caseIds, enabled) =>
  request.patch(`/projects/${projectId}/cases/enabled`, { case_ids: caseIds, enabled })

const importUrl = (projectId) => `/projects/${projectId}/case-imports/openapi`
export const apiPreviewOpenApi = (projectId, document) => request.post(`${importUrl(projectId)}/preview`, { document })
export const apiImportOpenApi = (projectId, payload) => request.post(importUrl(projectId), payload)

const dataCasesUrl = (projectId) => `/projects/${projectId}/case-imports/data-driven`
export const apiPreviewDataCases = (projectId, payload) => request.post(`${dataCasesUrl(projectId)}/preview`, payload)
export const apiImportDataCases = (projectId, payload) => request.post(dataCasesUrl(projectId), payload)

const datasetsUrl = (projectId) => `/projects/${projectId}/case-datasets`
export const apiDatasets = (projectId) => request.get(datasetsUrl(projectId))
export const apiDataset = (projectId, id) => request.get(`${datasetsUrl(projectId)}/${id}`)
export const apiCreateDataset = (projectId, payload) => request.post(datasetsUrl(projectId), payload)
export const apiUpdateDataset = (projectId, id, payload) => request.put(`${datasetsUrl(projectId)}/${id}`, payload)
export const apiDeleteDataset = (projectId, id, revision) => request.delete(`${datasetsUrl(projectId)}/${id}`, { params: { revision } })

// ---------- 执行 ----------
const executionOptions = (timeoutSeconds, environmentId) => ({
  timeout: Math.max(30000, (timeoutSeconds + 15) * 1000),
  params: { environment_id: environmentId || undefined },
})

export const apiRunCase = (id, timeoutSeconds = 10, environmentId) =>
  request.post(`/cases/${id}/run`, undefined, executionOptions(timeoutSeconds, environmentId))

export const apiDebugRun = (payload, environmentId) =>
  request.post('/cases/debug', payload, executionOptions(payload.timeout_s, environmentId))

/** 一键启用本项目全部草稿用例。 */
export const apiBulkEnableCases = (projectId) =>
  request.post(`/projects/${projectId}/cases/bulk-enable`)

/** 一键停用本项目全部启用用例。 */
export const apiBulkDisableCases = (projectId) =>
  request.post(`/projects/${projectId}/cases/bulk-disable`)

// ---------- 执行记录 ----------
export const apiRecords = (projectId, params = {}) =>
  request.get(`/projects/${projectId}/records`, { params })

export const apiRecordDetail = (id) => request.get(`/records/${id}`)

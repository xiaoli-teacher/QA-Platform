/** 环境变量接口。 */
import request from './request'

export const apiEnvVars = (projectId = 0) =>
  request.get('/env-vars', { params: { project_id: projectId } })

export const apiCreateEnvVar = (payload) => request.post('/env-vars', payload)

export const apiUpdateEnvVar = (id, payload) => request.put(`/env-vars/${id}`, payload)

export const apiDeleteEnvVar = (id) => request.delete(`/env-vars/${id}`)

const environmentsUrl = (projectId) => `/projects/${projectId}/environments`
export const apiEnvironments = (projectId) => request.get(environmentsUrl(projectId))
export const apiEnvironment = (projectId, id) => request.get(`${environmentsUrl(projectId)}/${id}`)
export const apiCreateEnvironment = (projectId, payload) => request.post(environmentsUrl(projectId), payload)
export const apiUpdateEnvironment = (projectId, id, payload) =>
  request.put(`${environmentsUrl(projectId)}/${id}`, payload)
export const apiDeleteEnvironment = (projectId, id) => request.delete(`${environmentsUrl(projectId)}/${id}`)

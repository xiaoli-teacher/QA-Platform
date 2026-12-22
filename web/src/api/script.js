/** 测试脚本接口。 */
import request from './request'

export const apiScripts = (projectId) =>
  request.get(`/projects/${projectId}/scripts`)

export const apiCreateScript = (projectId, payload) =>
  request.post(`/projects/${projectId}/scripts`, payload)

export const apiScript = (id) => request.get(`/scripts/${id}`)

export const apiUpdateScript = (id, payload) => request.put(`/scripts/${id}`, payload)

export const apiDeleteScript = (id) => request.delete(`/scripts/${id}`)

/** 同步执行脚本（后端有超时保护）；payload.code 传空 = 执行已保存代码。 */
export const apiRunScript = (id, payload = {}) => request.post(`/scripts/${id}/run`, payload)

/** 执行历史（最近 N 条）。 */
export const apiScriptRuns = (id, limit = 20) =>
  request.get(`/scripts/${id}/runs`, { params: { limit } })

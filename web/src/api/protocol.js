/** 协议测试接口：TCP / UDP / WebSocket / 自定义二进制。 */
import request from './request'

export const apiProtocolCases = (projectId) =>
  request.get(`/projects/${projectId}/protocol-cases`)

export const apiCreateProtocolCase = (projectId, payload) =>
  request.post(`/projects/${projectId}/protocol-cases`, payload)

export const apiProtocolCase = (id) => request.get(`/protocol-cases/${id}`)

export const apiUpdateProtocolCase = (id, payload) =>
  request.put(`/protocol-cases/${id}`, payload)

export const apiDeleteProtocolCase = (id) => request.delete(`/protocol-cases/${id}`)

/** 同步执行（带超时保护）；payload 可临时覆盖报文/预期/超时试跑。 */
export const apiRunProtocolCase = (id, payload = {}) =>
  request.post(`/protocol-cases/${id}/run`, payload)

/** 执行历史。 */
export const apiProtocolRuns = (id, limit = 20) =>
  request.get(`/protocol-cases/${id}/runs`, { params: { limit } })

/** 策划案/文档导入接口。 */
import request from './request'

// LLM 生成耗时可能几十秒到几分钟，覆盖 request.js 的全局 30s 超时
const LLM_TIMEOUT = 360000 // 6 分钟，略大于后端 LLM_TIMEOUT(300s)

/** 上传文档（multipart/form-data，file 必填）-> LLM 生成测试点。 */
export const apiImportDoc = (projectId, formData) =>
  request.post(`/projects/${projectId}/doc-imports`, formData, { timeout: LLM_TIMEOUT })

/** 粘贴文本（纯 JSON）-> LLM 生成测试点，单独调试无 multipart 的 422 坑。 */
export const apiImportDocText = (projectId, text) =>
  request.post(`/projects/${projectId}/doc-imports/text`, { text }, { timeout: LLM_TIMEOUT })

/** LLM 连通性自检。 */
export const apiLlmProbe = () =>
  request.post('/doc-imports/llm-probe', {}, { timeout: 40000 })

export const apiDocImports = (projectId, limit = 20) =>
  request.get(`/projects/${projectId}/doc-imports`, { params: { limit } })

export const apiDocImport = (id) => request.get(`/doc-imports/${id}`)

export const apiDeleteDocImport = (id) => request.delete(`/doc-imports/${id}`)

/** 勾选测试点转用例草稿；enable=true 时转换后直接启用。 */
export const apiConvertPoints = (id, indices, enable = false) =>
  request.post(`/doc-imports/${id}/convert`, { indices, enable })

/** 保存人工编辑（完成标记 / 备注 / 文字修改），整体覆盖。 */
export const apiSavePoints = (id, points) =>
  request.put(`/doc-imports/${id}/points`, { points }, { timeout: 30000 })

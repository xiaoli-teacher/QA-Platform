/** 统计看板与测试报告接口。projectId 传空 = 全部项目（全局聚合）。 */
import request from './request'

const withProject = (projectId, extra = {}) =>
  projectId ? { project_id: projectId, ...extra } : { ...extra }

export const apiOverview = (projectId) =>
  request.get('/stats/overview', { params: withProject(projectId) })

export const apiTrend = (projectId, days = 7) =>
  request.get('/stats/trend', { params: withProject(projectId, { days }) })

export const apiCaseRanking = (projectId, limit = 10) =>
  request.get('/stats/case-ranking', { params: withProject(projectId, { limit }) })

export const apiRecentBatches = (projectId, limit = 5, attentionOnly = false) =>
  request.get('/stats/recent-batches', {
    params: withProject(projectId, { limit, ...(attentionOnly ? { attention_only: true } : {}) }),
  })

/** 多维数据洞察：执行结果分布 / 项目健康度 / 响应耗时。 */
export const apiInsights = (projectId) =>
  request.get('/stats/insights', { params: withProject(projectId) })

/** 获取 HTML 报告文本（带 token 请求，前端用 srcdoc 渲染，避免 iframe 无法带鉴权头）。 */
export const apiReportHtml = (runId, download = false) =>
  request.get(`/batch-runs/${runId}/report`, {
    params: download ? { download: true } : {},
    responseType: 'text',
  })

export const apiComparisonBaselines = (runId) => request.get(`/batch-runs/${runId}/comparison-baselines`)

export const apiBatchComparison = (runId, baselineId) =>
  request.get(`/batch-runs/${runId}/compare`, { params: { baseline_id: baselineId } })

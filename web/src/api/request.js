/**
 * 统一请求封装。
 *
 * 约定后端返回 {code, message, data}，code=0 成功；
 * 拦截器直接把 data 剥出来返回，调用方拿到就是业务数据。
 */
import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'

const request = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
})

request.interceptors.request.use((config) => {
  const token = localStorage.getItem('qa_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

request.interceptors.response.use(
  (resp) => {
    // 纯文本/HTML 响应（如测试报告导出）不走统一 {code,data} 包装，直接返回原文
    const contentType = resp.headers?.['content-type'] || ''
    if (resp.config?.responseType === 'text' || contentType.includes('text/html')) {
      return resp.data
    }
    const body = resp.data
    if (body.code !== 0) {
      ElMessage.error(body.message || '请求失败')
      return Promise.reject(new Error(body.message || '请求失败'))
    }
    return body.data
  },
  (err) => {
    const body = err.response?.data
    const status = err.response?.status

    if (status === 401 || (status === 403 && [40301, 40302, 40303].includes(body?.code))) {
      localStorage.removeItem('qa_token')
      localStorage.removeItem('qa_user')
      ElMessage.error(body?.message || '登录已过期，请重新登录')
      // 避免重复跳转
      if (router.currentRoute.value.path !== '/login') {
        router.push('/login')
      }
    } else if (status === 422) {
      ElMessage.error(body?.message || '参数校验失败')
    } else if (status === 429) {
      ElMessage.warning(body?.message || '操作过于频繁或执行资源繁忙，请稍后重试')
    } else {
      const unavailable = err.code === 'ERR_NETWORK' || status >= 500
      ElMessage.error({
        message: body?.message || (unavailable ? '后端暂时不可用，请确认 QA 后端已启动并查看后端日志' : '请求失败'),
        grouping: true,
      })
    }
    return Promise.reject(err)
  },
)

export default request

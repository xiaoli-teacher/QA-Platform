/** 认证相关接口。 */
import request from './request'

export const apiRegister = (payload) => request.post('/auth/register', payload)

export const apiLogin = (payload) => request.post('/auth/login', payload)

export const apiMe = () => request.get('/auth/me')

export const apiChangePassword = (payload) => request.put('/auth/password', payload)

export const apiReviewUsers = (params) => request.get('/admin/users', { params })
export const apiReviewUser = (id, payload) => request.patch(`/admin/users/${id}/review`, payload)

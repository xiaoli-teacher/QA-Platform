/** 用户状态：token 与用户信息持久化到 localStorage。 */
import { defineStore } from 'pinia'
import { apiLogin, apiMe, apiRegister } from '@/api/auth'

export const useUserStore = defineStore('user', {
  state: () => ({
    token: localStorage.getItem('qa_token') || '',
    user: JSON.parse(localStorage.getItem('qa_user') || 'null'),
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    displayName: (state) => state.user?.nickname || state.user?.username || '未登录',
    isAdmin: (state) => state.user?.is_admin === true,
  },

  actions: {
    async login(payload) {
      const data = await apiLogin(payload)
      this._setAuth(data)
    },

    async register(payload) {
      return apiRegister(payload)
    },

    async fetchProfile() {
      this.user = await apiMe()
      localStorage.setItem('qa_user', JSON.stringify(this.user))
    },

    logout() {
      this.token = ''
      this.user = null
      localStorage.removeItem('qa_token')
      localStorage.removeItem('qa_user')
    },

    _setAuth(data) {
      this.token = data.access_token
      this.user = data.user
      localStorage.setItem('qa_token', data.access_token)
      localStorage.setItem('qa_user', JSON.stringify(data.user))
    },
  },
})

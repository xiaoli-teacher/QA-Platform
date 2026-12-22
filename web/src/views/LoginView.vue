<template>
  <div class="auth-page">
    <el-card class="auth-card" shadow="never">
      <div class="brand">
        <div class="logo">QA</div>
        <span class="brand-name">QA Platform</span>
      </div>

      <h2>登录</h2>
      <p class="sub">测试用例管理 · 自动化执行 · 质量报告</p>

      <el-form ref="formRef" :model="form" :rules="rules" size="large" @keyup.enter="submit">
        <el-form-item prop="username">
          <el-input v-model="form.username" placeholder="用户名" :prefix-icon="User" autocomplete="username" />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="密码"
            :prefix-icon="Lock"
            show-password
            autocomplete="current-password"
          />
        </el-form-item>
        <el-button type="primary" class="submit" size="large" :loading="loading" @click="submit">
          登 录
        </el-button>
      </el-form>

      <div class="switch-tip">
        还没有账号？
        <router-link to="/register">立即注册</router-link>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

const formRef = ref()
const loading = ref(false)
const form = reactive({ username: '', password: '' })

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  await formRef.value.validate().catch(() => Promise.reject())
  loading.value = true
  try {
    await userStore.login(form)
    ElMessage.success('登录成功')
    router.push(route.query.redirect || '/dashboard')
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page {
  height: 100%;
  display: grid;
  place-items: center;
  background: radial-gradient(1200px 600px at 20% -10%, #e7e9ff 0%, #f5f6fa 55%);
}
.auth-card {
  box-sizing: border-box;
  width: min(380px, calc(100vw - 24px));
  border-radius: 14px;
  padding: 8px 10px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-bottom: 20px;
}
.logo {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: #4f46e5;
  color: #fff;
  display: grid;
  place-items: center;
  font-weight: 700;
  font-size: 14px;
}
.brand-name {
  font-weight: 650;
  font-size: 15px;
}
h2 {
  margin: 0 0 4px;
  font-size: 20px;
  font-weight: 650;
}
.sub {
  color: #6f7689;
  font-size: 13px;
  margin: 0 0 22px;
}
.submit {
  width: 100%;
  margin-top: 4px;
  letter-spacing: 6px;
}
.switch-tip {
  text-align: center;
  margin-top: 16px;
  color: #6f7689;
  font-size: 13px;
}
.switch-tip a {
  color: #4f46e5;
  font-weight: 500;
  text-decoration: none;
}
</style>

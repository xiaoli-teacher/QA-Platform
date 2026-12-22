<template>
  <div class="auth-page">
    <el-card class="auth-card" shadow="never">
      <div class="brand">
        <div class="logo">QA</div>
        <span class="brand-name">QA Platform</span>
      </div>

      <h2>注册账号</h2>
      <p class="sub">提交注册申请，管理员审核通过后即可登录</p>

      <el-form v-if="!submitted" ref="formRef" :model="form" :rules="rules" size="large" @keyup.enter="submit">
        <el-form-item prop="username">
          <el-input v-model="form.username" placeholder="用户名（3-32 位，字母数字下划线）" :prefix-icon="User" />
        </el-form-item>
        <el-form-item prop="nickname">
          <el-input v-model="form.nickname" placeholder="昵称（可选）" />
        </el-form-item>
        <el-form-item prop="password">
          <el-input v-model="form.password" type="password" placeholder="密码（至少 12 位，含字母和数字）" :prefix-icon="Lock" show-password />
        </el-form-item>
        <el-form-item prop="confirm">
          <el-input v-model="form.confirm" type="password" placeholder="确认密码" :prefix-icon="Lock" show-password />
        </el-form-item>
        <el-button type="primary" class="submit" size="large" :loading="loading" @click="submit">
          提交注册申请
        </el-button>
      </el-form>
      <el-result v-else icon="success" title="申请已提交" sub-title="请等待管理员审核，审核通过后使用原账号密码登录。" />

      <div class="switch-tip">
        已有账号？
        <router-link to="/login">去登录</router-link>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { Lock, User } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

const formRef = ref()
const loading = ref(false)
const submitted = ref(false)
const form = reactive({ username: '', nickname: '', password: '', confirm: '' })

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 32, message: '用户名长度需在 3-32 位之间', trigger: 'blur' },
    { pattern: /^[\w-]+$/, message: '只能包含字母、数字、下划线和中划线', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 12, max: 64, message: '密码需为 12-64 位', trigger: 'blur' },
    { pattern: /^(?=.*[A-Za-z])(?=.*\d).+$/, message: '密码需要包含字母和数字', trigger: 'blur' },
  ],
  confirm: [
    {
      validator: (_, v, cb) => {
        if (!v) cb(new Error('请再次输入密码'))
        else if (v !== form.password) cb(new Error('两次输入的密码不一致'))
        else cb()
      },
      trigger: 'blur',
    },
  ],
}

async function submit() {
  if (loading.value || submitted.value) return
  loading.value = true
  try {
    await formRef.value.validate()
    await userStore.register({
      username: form.username,
      password: form.password,
      nickname: form.nickname,
    })
    form.password = form.confirm = ''
    submitted.value = true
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
  width: 380px;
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

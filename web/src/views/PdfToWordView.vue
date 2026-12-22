<template>
  <section class="tool">
    <h1>PDF 转 Word</h1>
    <p>上传 8 MB 以内的 PDF，选择适合的转换方式。</p>
    <el-radio-group v-model="mode" :disabled="busy" aria-label="转换方式">
      <el-radio-button value="structured">可编辑版式</el-radio-button>
      <el-radio-button value="layout">页面图片</el-radio-button>
      <el-radio-button value="editable">提取可编辑文字</el-radio-button>
    </el-radio-group>
    <el-alert :title="modeHints[mode]"
      type="info" :closable="false" />
    <form class="actions" @submit.prevent="convert">
      <input type="file" accept=".pdf,application/pdf" aria-label="选择 PDF" :disabled="busy" @change="selectFile" />
      <el-button native-type="submit" type="primary" :loading="busy" :disabled="!file">转换并下载</el-button>
    </form>
    <p v-if="message" role="status">{{ message }}</p>
    <el-alert v-for="warning in warnings" :key="warning" :title="warning" type="warning" :closable="false" />
  </section>
</template>

<script setup>
import { ref } from 'vue'

const file = ref(null)
const busy = ref(false)
const message = ref('')
const mode = ref('structured')
const warnings = ref([])
const modeHints = {
  structured: '重建可编辑段落和表格。检测到大面积背景叠放时，会移除装饰并重排正文。扫描件需先做 OCR，最多 40 页。',
  layout: '保留原页尺寸，裁掉图片四周的白边。纯图片页的原图可独立查看，复杂页面以最高 300 DPI 合成。最多 40 页。',
  editable: '提取可编辑文字，表格和版式会简化。扫描件需先做 OCR，最多 100 页。',
}

function selectFile(event) {
  file.value = event.target.files[0] || null
  message.value = ''
  warnings.value = []
  if (file.value?.size > 8 * 1024 * 1024) {
    file.value = null
    event.target.value = ''
    message.value = '文件超过 8 MB。'
  }
}

async function convert() {
  if (!file.value || busy.value) return
  busy.value = true
  message.value = ''
  warnings.value = []
  try {
    const data = new FormData()
    data.append('file', file.value)
    data.append('mode', mode.value)
    const response = await fetch('/api/v1/test-tools/pdf-to-word', {
      method: 'POST', body: data,
      headers: { Authorization: 'Bearer ' + (localStorage.getItem('qa_token') || '') },
      signal: AbortSignal.timeout(90000),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => null)
      const validation = error?.data || error?.detail
      if (response.status === 422 && Array.isArray(validation) && validation.some(item => item.loc?.includes('mode'))) {
        throw new Error('当前后端还在使用旧版转换接口，请关闭旧 QA 后端并重新启动，再刷新页面。')
      }
      throw new Error(error?.message || '转换失败，请重试。')
    }
    const notices = response.headers.get('X-QA-Conversion-Warnings')
    if (notices) warnings.value = JSON.parse(decodeURIComponent(notices))
    const blob = await response.blob()
    if (!response.headers.get('content-type')?.includes('wordprocessingml.document')) {
      throw new Error('服务器未返回 Word 文件，请确认前端连接的是 QA 平台后端。')
    }
    const objectUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = file.value.name.replace(/\.pdf$/i, '') + '.docx'
    link.click()
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
    message.value = '转换完成，已发起下载。'
  } catch (error) {
    message.value = ['AbortError', 'TimeoutError'].includes(error.name) ? '请求超时，请减少 PDF 页数后重试。' : error.message
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.tool { max-width: 840px; margin: auto; padding: 24px; background: white; border: 1px solid #dce5ef; border-radius: 14px; }
h1 { margin-top: 0; }
.actions { display: flex; gap: 16px; flex-wrap: wrap; align-items: center; margin-top: 20px; }
</style>

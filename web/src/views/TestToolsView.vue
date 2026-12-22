<template>
  <section class="tools">
    <h1>{{ $route.meta.title }}</h1>
    <p class="muted">转换和校验在浏览器本地完成。</p>
    <div v-if="$route.meta.tool !== 'json'">
        <div class="tool-card">
          <el-select v-model="mode" aria-label="输入类型">
            <el-option label="Unix 时间戳（秒）" value="seconds" />
            <el-option label="Unix 时间戳（毫秒）" value="milliseconds" />
            <el-option label="ISO 时间（带时区）" value="iso" />
          </el-select>
          <form class="actions" @submit.prevent="calculate">
            <el-input v-model="timeInput" :placeholder="mode === 'iso' ? '2026-12-08T09:30:00+08:00' : '输入整数时间戳'"
              aria-label="待转换时间" maxlength="64" @input="clearTime" />
            <el-button type="primary" native-type="submit">转换</el-button>
            <el-button @click="useNow">当前时间</el-button>
          </form>
          <el-alert v-if="timeError" :title="timeError" type="error" :closable="false" />
          <div v-for="[label, value] in timeRows" :key="label" class="result-row">
            <strong>{{ label }}</strong><code>{{ value }}</code>
            <el-button link type="primary" @click="copy(value)">复制</el-button>
          </div>
        </div>
    </div>
    <div v-else>
        <div class="tool-card">
          <div class="editors">
            <el-input v-model="jsonInput" type="textarea" :rows="13" placeholder="粘贴 JSON"
              aria-label="JSON 输入" maxlength="200000" @input="clearJson" />
            <el-input :model-value="jsonOutput" type="textarea" :rows="13" readonly
              placeholder="转换结果" aria-label="JSON 结果" />
          </div>
          <div class="actions">
            <el-button type="primary" @click="processJson('format')">格式化</el-button>
            <el-button @click="processJson('minify')">压缩</el-button>
            <el-button @click="processJson('validate')">校验</el-button>
            <el-button :disabled="!jsonOutput" @click="copy(jsonOutput)">复制结果</el-button>
          </div>
          <el-alert v-if="jsonMessage" :title="jsonMessage" :type="jsonError ? 'error' : 'success'" :closable="false" />
        </div>
    </div>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { convertTime, formatJson } from '@/testTools.mjs'

const mode = ref('seconds')
const timeInput = ref('')
const timeError = ref('')
const timeResult = ref(null)
const jsonInput = ref('')
const jsonOutput = ref('')
const jsonMessage = ref('')
const jsonError = ref(false)
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
const localFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'medium' })
const timeRows = computed(() => {
  const result = timeResult.value
  return result ? [
    ['Unix 秒', String(result.seconds)], ['Unix 毫秒', String(result.milliseconds)],
    ['UTC', result.date.toISOString()], [zone, localFormat.format(result.date)],
  ] : []
})

function clearTime() {
  timeResult.value = null
  timeError.value = ''
}
watch(mode, clearTime, { flush: 'sync' })

function calculate() {
  clearTime()
  try { timeResult.value = convertTime(timeInput.value, mode.value) }
  catch (error) { timeError.value = error.message }
}

function useNow() {
  const now = new Date()
  timeInput.value = mode.value === 'iso' ? now.toISOString()
    : String(mode.value === 'seconds' ? Math.floor(now.getTime() / 1000) : now.getTime())
  calculate()
}

function clearJson() {
  jsonOutput.value = ''
  jsonMessage.value = ''
}

function processJson(action) {
  clearJson()
  try {
    if (action === 'validate') JSON.parse(jsonInput.value)
    else jsonOutput.value = formatJson(jsonInput.value, action === 'format' ? 2 : 0)
    jsonError.value = false
    jsonMessage.value = 'JSON 有效'
  } catch (error) {
    jsonError.value = true
    jsonMessage.value = error instanceof SyntaxError ? 'JSON 无效，' + error.message : error.message
  }
}

async function copy(value) {
  try {
    await navigator.clipboard.writeText(value)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('无法访问剪贴板，请手动选中复制')
  }
}
</script>

<style scoped>
.tools { max-width: 1080px; margin: auto; color: #17263d; }
h1 { margin: 0 0 6px; }
.muted { color: #52647b; margin: 0 0 12px; }
.tool-card { background: white; border: 1px solid #dce5ef; border-radius: 14px; padding: 18px; }
.el-select { width: min(100%, 260px); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
.actions .el-input { flex: 1 1 230px; }
.actions .el-button { margin: 0; }
.editors { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr)); gap: 12px; }
.editors :deep(textarea) { font-family: Consolas, monospace; }
.result-row { display: grid; grid-template-columns: minmax(90px, 1fr) minmax(0, 3fr) auto; gap: 12px;
  padding: 10px 0; border-top: 1px solid #e8edf3; align-items: center; }
.result-row code { overflow-wrap: anywhere; }
</style>

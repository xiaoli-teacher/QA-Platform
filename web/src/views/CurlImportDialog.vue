<template>
  <el-dialog :model-value="true" title="从 cURL 导入请求" width="min(740px, 96vw)"
    :close-on-click-modal="false" @update:model-value="open => !open && emit('close')">
    <div class="curl-import">
      <label class="curl-label">
        cURL 命令
        <el-input v-model="command" type="textarea" :rows="7" resize="vertical"
          placeholder="curl 'https://example.test/api/items?limit=10' -H 'Accept: application/json'"
          @input="clearPreview" />
      </label>
      <div class="parse-row">
        <el-button :disabled="!command.trim()" @click="preview">解析请求</el-button>
        <span>支持 Bash 引号和续行格式，解析在浏览器内完成。</span>
      </div>
      <el-alert v-if="error || target.error" :title="error || target.error" type="error" :closable="false" />
      <template v-if="parsed">
        <el-checkbox v-model="useBase" :disabled="relativeRequired || !baseUrl">使用当前执行目标的 Base URL</el-checkbox>
        <div v-if="target.url" class="target-preview">
          <el-tag size="small">{{ parsed.method }}</el-tag>
          <code>{{ target.fullUrl }}</code>
        </div>
        <span class="request-summary">{{ Object.keys(parsed.headers).length }} 个请求头 ·
          {{ parsed.body_type === 'raw' ? '以 Raw 导入请求体' : '无请求体' }}</span>
        <el-alert v-for="notice in parsed.notices" :key="notice" :title="notice" type="info" :closable="false" />
      </template>
    </div>
    <template #footer>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :disabled="!target.url" @click="applyDraft">填入草稿</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { parseCurl, relativeCurlUrl } from '@/utils/curlImport'

const props = defineProps({
  baseUrl: { type: String, default: '' },
  relativeRequired: Boolean,
})
const emit = defineEmits(['close', 'apply'])
const command = ref('')
const parsed = ref(null)
const error = ref('')
const useBase = ref(props.relativeRequired)
const target = computed(() => {
  if (!parsed.value) return {}
  try {
    const relative = useBase.value || props.relativeRequired
    const url = relative ? relativeCurlUrl(parsed.value.url, props.baseUrl.trim()) : parsed.value.url
    if (url.length > 500) throw new Error('用例请求地址最多 500 字符，可将多余的查询项移到 Params')
    const fullUrl = relative ? props.baseUrl.trim().replace(/\/+$/, '') + url : url
    return { url, fullUrl }
  } catch (err) {
    return { error: err.message }
  }
})

function clearPreview() {
  parsed.value = null
  error.value = ''
}

function preview() {
  clearPreview()
  try {
    parsed.value = parseCurl(command.value)
  } catch (err) {
    error.value = err.message
  }
}

function applyDraft() {
  if (!target.value.url) return
  const { method, headers, body, body_type: bodyType } = parsed.value
  emit('apply', { method, url: target.value.url, headers, body, body_type: bodyType })
}
</script>

<style scoped>
.curl-import, .curl-label { display: grid; gap: 10px; }
.curl-label :deep(textarea) { font: 13px/1.5 Consolas, monospace; }
.parse-row, .target-preview { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.parse-row span, .request-summary { color: #606266; font-size: 13px; }
.target-preview { border-radius: 6px; padding: 8px 10px; background: #f2f6fc; overflow-wrap: anywhere; }
.target-preview code { min-width: 0; }
</style>

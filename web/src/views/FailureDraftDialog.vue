<template>
  <el-dialog :model-value="true" title="缺陷草稿" width="min(760px, 96vw)" append-to-body
    :close-on-click-modal="false" @update:model-value="open => !open && emit('close')">
    <label class="draft-label">
      缺陷说明（Markdown）
      <el-input ref="editor" v-model="draft" type="textarea" :rows="17" resize="vertical" />
    </label>
    <template #footer>
      <div class="draft-actions">
        <el-button :disabled="!draft.trim()" @click="download">下载 Markdown</el-button>
        <el-button type="primary" :disabled="!draft.trim()" @click="copy">复制 Markdown</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { buildFailureDraft } from '@/utils/failureDraft'

const props = defineProps({ source: { type: Object, required: true } })
const emit = defineEmits(['close'])
const draft = ref(buildFailureDraft(props.source))
const editor = ref()

async function copy() {
  try {
    await navigator.clipboard.writeText(draft.value)
    ElMessage.success('已复制 Markdown')
  } catch {
    editor.value?.focus()
    editor.value?.select()
    ElMessage.info('已选中草稿，可使用系统菜单复制')
  }
}

function download() {
  const { batch, recordId } = props.source
  const reference = batch?.id || recordId
  const filename = Number.isSafeInteger(reference) ? `qa-issue-${batch ? 'batch' : 'run'}-${reference}.md` : 'qa-issue.md'
  const url = URL.createObjectURL(new Blob([draft.value], { type: 'text/markdown;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<style scoped>
.draft-label { display: grid; gap: 8px; font-weight: 500; }
.draft-label :deep(textarea) { font: 13px/1.6 Consolas, monospace; }
.draft-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.draft-actions .el-button { margin-left: 0; }
</style>

<template>
  <el-select v-model="selection" :disabled="disabled || loading" :loading="loading" aria-label="执行环境">
    <el-option :value="0" label="项目默认" />
    <el-option v-for="env in environments" :key="env.id" :value="env.id"
      :label="`${env.name} · ${env.base_url}`" />
  </el-select>
</template>

<script setup>
defineProps({
  environments: { type: Array, required: true },
  disabled: Boolean,
  loading: Boolean,
})

const selection = defineModel({ type: Number, required: true })
</script>

import { ref, watch } from 'vue'
import { apiEnvironments } from '@/api/env'

export function useEnvironments(projectId) {
  const environments = ref([])
  const loading = ref(false)
  const failed = ref(false)
  let requestId = 0

  async function reload() {
    const id = projectId.value
    const generation = ++requestId
    environments.value = []
    failed.value = false
    loading.value = Boolean(id)
    if (!id) return
    try {
      const rows = await apiEnvironments(id)
      if (generation === requestId) environments.value = rows
    } catch {
      if (generation === requestId) failed.value = true
    } finally {
      if (generation === requestId) loading.value = false
    }
  }

  watch(projectId, reload, { immediate: true })
  return { environments, loading, failed, reload }
}

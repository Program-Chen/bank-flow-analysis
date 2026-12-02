import { onMounted, onUnmounted, ref } from 'vue'

export function useCompactViewport() {
  const query = window.matchMedia('(max-width: 800px)')
  const compact = ref(query.matches)
  const update = (event: MediaQueryListEvent) => { compact.value = event.matches }

  onMounted(() => query.addEventListener('change', update))
  onUnmounted(() => query.removeEventListener('change', update))
  return compact
}

<template>
  <div class="date-range-field">
    <div v-if="compact" class="native-date-range">
      <label>{{ startPlaceholder }}<input v-model="startDate" type="date" :max="endDate || undefined" @change="updateCompactRange" /></label>
      <label>{{ endPlaceholder }}<input v-model="endDate" type="date" :min="startDate || undefined" @change="updateCompactRange" /></label>
    </div>
    <el-date-picker
      v-else
      :model-value="modelValue"
      type="daterange"
      value-format="YYYY-MM-DD"
      range-separator="至"
      :start-placeholder="startPlaceholder"
      :end-placeholder="endPlaceholder"
      clearable
      unlink-panels
      @update:model-value="updateValue"
      @change="emit('change', $event as string[] | null)"
    />
    <el-tooltip v-if="modelValue?.length || (compact && (startDate || endDate))" content="清除日期">
      <el-button :icon="CircleClose" circle aria-label="清除日期" class="clear-date" @click="clear" />
    </el-tooltip>
  </div>
</template>

<script setup lang="ts">
import { CircleX as CircleClose } from '@lucide/vue'
import { ref, watch } from 'vue'
import { useCompactViewport } from '../utils/useCompactViewport'

const props = withDefaults(defineProps<{ modelValue?: string[] | null; startPlaceholder?: string; endPlaceholder?: string }>(), {
  modelValue: () => [], startPlaceholder: '开始日期', endPlaceholder: '结束日期',
})
const emit=defineEmits<{ 'update:modelValue':[value:string[]]; change:[value:string[]|null] }>()
const compact = useCompactViewport()
const startDate = ref('')
const endDate = ref('')

watch(() => props.modelValue, (range) => {
  startDate.value = range?.[0] || ''
  endDate.value = range?.[1] || ''
}, { immediate: true })

function updateValue(value:string[]|null){emit('update:modelValue',value || [])}

function updateCompactRange() {
  if (!startDate.value || !endDate.value) {
    if (props.modelValue?.length) clear()
    return
  }
  if (startDate.value > endDate.value) return
  const range = [startDate.value, endDate.value]
  updateValue(range)
  emit('change', range)
}

function clear() {
  startDate.value = ''
  endDate.value = ''
  updateValue([])
  emit('change', [])
}
</script>

<style scoped>
.date-range-field{display:flex;align-items:center;gap:6px;min-width:0}.date-range-field :deep(.el-date-editor){width:100%}.clear-date{flex:0 0 32px}
.native-date-range { flex: 1; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; min-width: 0; }
.native-date-range label { display: grid; gap: 3px; color: light-dark(#52615b, var(--app-muted)); font-size: 12px; line-height: 1.4; }
.native-date-range input { width: 100%; min-width: 0; min-height: 40px; padding: 6px; border: 1px solid light-dark(#d9e1dd, var(--app-border)); border-radius: 4px; color: light-dark(#283631, var(--app-text)); background: light-dark(#fff, var(--app-surface)); font: inherit; font-size: 16px; }
@media (max-width: 440px) { .native-date-range { grid-template-columns: minmax(0, 1fr); } }
</style>

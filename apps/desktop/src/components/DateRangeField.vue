<template>
  <div class="date-range-field">
    <el-date-picker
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
    <el-tooltip v-if="modelValue?.length" content="清除日期">
      <el-button :icon="CircleClose" circle aria-label="清除日期" class="clear-date" @click="clear" />
    </el-tooltip>
  </div>
</template>

<script setup lang="ts">
import { CircleClose } from '@element-plus/icons-vue'

withDefaults(defineProps<{ modelValue?: string[] | null; startPlaceholder?: string; endPlaceholder?: string }>(), {
  modelValue: () => [], startPlaceholder: '开始日期', endPlaceholder: '结束日期',
})
const emit=defineEmits<{ 'update:modelValue':[value:string[]]; change:[value:string[]|null] }>()
function updateValue(value:string[]|null){emit('update:modelValue',value || [])}
function clear(){emit('update:modelValue',[]);emit('change',[])}
</script>

<style scoped>
.date-range-field{display:flex;align-items:center;gap:6px;min-width:0}.date-range-field :deep(.el-date-editor){width:100%}.clear-date{flex:0 0 32px}
</style>

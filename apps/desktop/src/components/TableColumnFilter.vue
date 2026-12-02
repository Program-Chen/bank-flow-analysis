<template>
  <div class="column-filter-header">
    <button class="column-sort-trigger" type="button" :title="`${label}排序`" :aria-label="`${label}排序`" @click="handleSortClick">
      <span>{{ label }}</span><el-icon><SortUp v-if="sortOrder === 'ascending'"/><SortDown v-else-if="sortOrder === 'descending'"/><Sort v-else/></el-icon>
    </button>
    <el-popover v-model:visible="popoverVisible" trigger="click" placement="bottom-start" :width="mode === 'number' ? 340 : 270" popper-class="column-filter-popper">
      <template #reference><button class="column-filter-trigger" :class="{ active: hasValue }" type="button" :title="`${label}筛选`" :aria-label="`${label}筛选`" @click.stop><el-icon><Filter /></el-icon></button></template>

    <div class="column-filter-panel" @click.stop>
      <template v-if="mode === 'select'">
        <el-input v-model="filterQuery" clearable placeholder="搜索该列内容" />
        <el-checkbox-group :model-value="selectedValues" class="option-list" @update:model-value="updateSelect">
          <el-checkbox v-for="item in visibleOptions" :key="item.value" :value="item.value">
            <span>{{ item.label }}</span><small v-if="item.count">{{ item.count }}</small>
          </el-checkbox>
        </el-checkbox-group>
        <div v-if="matchedOptionCount > visibleOptions.length" class="option-limit">还有 {{ matchedOptionCount - visibleOptions.length }} 项，请输入关键词继续查找</div>
      </template>
      <div v-else-if="mode === 'number'" class="numeric-filter-content">
        <div class="filter-section-title"><strong>数值条件</strong></div>
        <div class="number-condition">
          <el-select :model-value="rangeValue.operator || 'gte'" aria-label="比较方式" @update:model-value="updateOperator">
            <el-option v-for="item in numericOperators" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
          <el-input-number :model-value="rangeValue.value" :controls="false" placeholder="输入数值" @update:model-value="updateNumber('value', $event)" />
          <el-input-number v-if="rangeValue.operator === 'between'" :model-value="rangeValue.value2" :controls="false" placeholder="结束数值" @update:model-value="updateNumber('value2', $event)" />
        </div>
        <div class="numeric-values-section">
          <div class="filter-section-title"><strong>当前可选值</strong><span>{{ matchedOptionCount }} 项</span></div>
          <el-input v-if="options.length > 8" v-model="filterQuery" clearable placeholder="搜索具体数值" />
          <el-checkbox-group :model-value="numericSelectedValues" class="option-list numeric-option-list" @update:model-value="updateNumericValues">
            <el-checkbox v-for="item in visibleOptions" :key="item.value" :value="item.value">
              <span>{{ item.label }}</span><small v-if="item.count != null">{{ item.count }}</small>
            </el-checkbox>
          </el-checkbox-group>
          <div v-if="!matchedOptionCount" class="empty-options">当前数据中没有可选数值</div>
          <div v-else-if="matchedOptionCount > visibleOptions.length" class="option-limit">还有 {{ matchedOptionCount - visibleOptions.length }} 项，请输入数值继续查找</div>
          <small v-if="hasRangeValue && numericSelectedValues.length" class="intersection-note">范围和具体值同时设置时，只显示同时符合的记录</small>
        </div>
      </div>
      <el-date-picker
        v-else-if="mode === 'date'"
        :model-value="dateValue"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        @update:model-value="updateDate"
      />
      <el-input v-else :model-value="String(modelValue || '')" clearable :placeholder="`搜索${label}`" @update:model-value="$emit('update:modelValue', $event)" />
      <div class="filter-actions">
        <el-button class="show-all-action" text type="primary" title="清除当前列的筛选条件" @click="showAll">清除此列</el-button>
        <span v-if="hasValue">筛选已生效</span><span v-else>当前未筛选</span>
      </div>
    </div>
    </el-popover>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowDown as SortDown, ArrowDownUp as Sort, ArrowUp as SortUp, Filter } from '@lucide/vue'
import { hasNumericFilter, numericComparisonOptions as numericOperators, type NumericFilter, type NumericOperator } from '../utils/tableFilters'

type FilterOption = { label: string; value: string; count?: number }
const props = withDefaults(defineProps<{
  label: string
  modelValue?: string | string[] | NumericFilter | null
  mode?: 'text' | 'select' | 'number' | 'date'
  options?: FilterOption[]
  loadOptions?: () => FilterOption[]
  manualSort?: boolean
  sortOrder?: 'ascending' | 'descending' | null
}>(), { modelValue: '', mode: 'text', options: () => [], manualSort: false, sortOrder: null })

const emit = defineEmits<{ 'update:modelValue': [value: string | string[] | NumericFilter | null]; 'sort-change': [value: 'ascending' | 'descending' | null] }>()
const filterQuery = ref('')
const popoverVisible = ref(false)
const options = computed(() => popoverVisible.value ? (props.loadOptions ? props.loadOptions() : props.options) : [])
const selectedValues = computed(() => Array.isArray(props.modelValue) ? props.modelValue : [])
const matchedOptions = computed(() => {
  const query = filterQuery.value.trim().toLowerCase()
  return query ? options.value.filter(item => item.label.toLowerCase().includes(query) || item.value.toLowerCase().includes(query)) : options.value
})
const visibleOptions = computed(() => matchedOptions.value.slice(0, 200))
const matchedOptionCount = computed(() => matchedOptions.value.length)
const dateValue = computed(() => Array.isArray(props.modelValue) ? props.modelValue : [])
const rangeValue = computed<NumericFilter>(() => !Array.isArray(props.modelValue) && typeof props.modelValue === 'object' && props.modelValue ? props.modelValue : {})
const numericSelectedValues = computed(() => rangeValue.value.values || [])
const hasRangeValue = computed(() => rangeValue.value.operator === 'between'
  ? rangeValue.value.value != null || rangeValue.value.value2 != null
  : rangeValue.value.value != null || rangeValue.value.min != null || rangeValue.value.max != null)
const hasValue = computed(() => {
  if (Array.isArray(props.modelValue)) return props.modelValue.length > 0
  if (props.mode === 'number') return hasNumericFilter(rangeValue.value)
  return String(props.modelValue || '').trim().length > 0
})

function updateSelect(value: string[]) { emit('update:modelValue', value) }
function updateDate(value: string[] | null) { emit('update:modelValue', value || []) }
function updateOperator(operator: NumericOperator) { emit('update:modelValue', { ...rangeValue.value, operator, value: rangeValue.value.value ?? null, value2: operator === 'between' ? rangeValue.value.value2 ?? null : null }) }
function updateNumber(key: 'value' | 'value2', value: number | null | undefined) { emit('update:modelValue', { ...rangeValue.value, operator: rangeValue.value.operator || 'gte', [key]: value }) }
function updateNumericValues(values: string[]) { emit('update:modelValue', { ...rangeValue.value, values }) }
function clear() { filterQuery.value = ''; emit('update:modelValue', props.mode === 'number' ? {} : props.mode === 'select' || props.mode === 'date' ? [] : '') }
function showAll() { clear(); popoverVisible.value = false }
function handleSortClick(event:MouseEvent){if(!props.manualSort)return;event.stopPropagation();emit('sort-change',props.sortOrder===null?'ascending':props.sortOrder==='ascending'?'descending':null)}
</script>

<style scoped>
.column-filter-header{width:100%;min-width:0;display:flex;align-items:center;flex-wrap:nowrap;gap:5px;overflow:hidden}.column-sort-trigger{min-width:0;flex:1;display:flex;align-items:center;flex-wrap:nowrap;gap:5px;padding:3px 0;border:0;background:transparent;color:inherit;font:inherit;font-weight:600;text-align:left;cursor:pointer;overflow:hidden;white-space:nowrap}.column-sort-trigger span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;word-break:keep-all}.column-sort-trigger .el-icon{flex:0 0 14px;color:light-dark(#a2afbf, var(--app-muted));font-size:13px}.column-sort-trigger:hover{color:light-dark(#2468ad, var(--app-link))}.column-filter-trigger{width:22px;height:22px;flex:0 0 22px;display:inline-flex;align-items:center;justify-content:center;padding:0;border:1px solid light-dark(#cfdae8, var(--app-border));border-radius:5px;background:light-dark(#fff, var(--app-surface));color:light-dark(#75869c, var(--app-muted));cursor:pointer}.column-filter-trigger:hover,.column-filter-trigger.active{border-color:light-dark(#4b83c2, var(--app-link));color:light-dark(#2468ad, var(--app-link));background:light-dark(#edf5ff, var(--app-surface))}.column-filter-trigger .el-icon{font-size:13px}.column-filter-panel>.el-select,.column-filter-panel>.el-input,.column-filter-panel>.el-date-editor{width:100%}.option-list{display:flex;flex-direction:column;align-items:stretch;max-height:280px;overflow:auto;margin-top:8px;border-top:1px solid light-dark(#edf1f5, var(--app-border))}.option-list .el-checkbox{margin:0;padding:7px 3px;border-bottom:1px solid light-dark(#f0f3f7, var(--app-border));height:auto}.option-list .el-checkbox :deep(.el-checkbox__label){display:flex;justify-content:space-between;align-items:center;gap:8px;width:100%;min-width:0}.option-list span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.option-list small{color:light-dark(#8b98a9, var(--app-muted));flex:0 0 auto}.option-limit,.empty-options{padding-top:8px;color:light-dark(#8b98a9, var(--app-muted));font-size:12px}.number-condition{display:grid;grid-template-columns:110px 1fr;gap:8px}.number-condition>.el-select,.number-condition>.el-input-number{width:100%}.number-condition>.el-input-number:last-child{grid-column:2}.filter-section-title{display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin-bottom:8px}.filter-section-title strong{color:light-dark(#344a64, var(--app-link));font-size:13px}.filter-section-title span{color:light-dark(#8a97a8, var(--app-muted));font-size:11px}.numeric-values-section{margin-top:14px;padding-top:12px;border-top:1px solid light-dark(#e4eaf1, var(--app-border))}.numeric-values-section>.el-input{width:100%}.numeric-option-list{max-height:210px}.intersection-note{display:block;margin-top:8px;color:light-dark(#6e7e92, var(--app-muted))}.filter-actions{display:flex;align-items:center;justify-content:space-between;margin-top:10px;padding-top:8px;border-top:1px solid light-dark(#edf1f5, var(--app-border));color:light-dark(#8794a5, var(--app-muted));font-size:12px}.show-all-action{height:26px!important;margin-left:-8px;padding:0 8px!important;font-size:12px!important}
</style>

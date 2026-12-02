<template>
  <div class="enhanced-column-header">
    <button class="sort-button" type="button" :title="sortTitle" :aria-label="`${label}排序`" @click.stop="cycleSort">
      <span>{{ label }}</span>
      <el-icon :class="{ active: sortOrder }"><SortUp v-if="sortOrder === 'ascending'" /><SortDown v-else-if="sortOrder === 'descending'" /><Sort v-else /></el-icon>
    </button>
    <el-popover v-model:visible="visible" trigger="click" placement="bottom-start" :width="numeric ? 340 : 286" popper-class="enhanced-column-popper">
      <template #reference>
        <button class="filter-button" :class="{ active: hasActiveFilter }" type="button" :title="`${label}筛选`" :aria-label="`${label}筛选`" @click.stop>
          <el-icon><Filter /></el-icon><b v-if="!numeric && activeValues.length">{{ activeValues.length }}</b>
        </button>
      </template>
      <div class="enhanced-column-panel" @click.stop>
        <div class="sort-actions">
          <button :class="{ active: sortOrder === 'ascending' }" type="button" @click="setSort('ascending')"><el-icon><SortUp /></el-icon>升序</button>
          <button :class="{ active: sortOrder === 'descending' }" type="button" @click="setSort('descending')"><el-icon><SortDown /></el-icon>降序</button>
          <button :disabled="!sortOrder" type="button" @click="setSort(null)">取消排序</button>
        </div>
        <div v-if="numeric" class="numeric-filter-content">
          <div class="filter-section-title"><strong>数值条件</strong></div>
          <div class="numeric-condition">
            <el-select v-model="numericDraft.operator" placeholder="选择条件" aria-label="比较方式">
              <el-option v-for="item in numericOperators" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
            <el-input-number v-model="numericDraft.value" :controls="false" placeholder="输入数值" />
            <el-input-number v-if="numericDraft.operator === 'between'" v-model="numericDraft.value2" :controls="false" placeholder="结束数值" />
          </div>
          <div class="numeric-values-section">
            <div class="filter-section-title"><strong>当前可选值</strong><span>{{ matchedOptions.length }} 项</span></div>
            <el-input v-if="options.length > 8" v-model="query" clearable placeholder="搜索具体数值" />
            <el-checkbox-group v-model="numericDraft.values" class="value-list numeric-value-list">
              <el-checkbox v-for="item in visibleOptions" :key="item.value" :value="item.value">
                <span>{{ item.label }}</span><small>{{ item.count }}</small>
              </el-checkbox>
            </el-checkbox-group>
            <div v-if="!matchedOptions.length" class="empty-options">当前数据中没有可选数值</div>
            <small v-if="hasNumericRange && numericDraft.values?.length" class="intersection-note">范围和具体值同时设置时，只显示同时符合的记录</small>
          </div>
        </div>
        <el-input v-else-if="options.length > 8" v-model="query" clearable placeholder="搜索该列内容" />
        <el-checkbox-group v-if="!numeric" v-model="draft" class="value-list">
          <el-checkbox v-for="item in visibleOptions" :key="item.value" :value="item.value">
            <span>{{ item.label }}</span><small>{{ item.count }}</small>
          </el-checkbox>
        </el-checkbox-group>
        <div v-if="matchedOptions.length > visibleOptions.length" class="option-limit">还有 {{ matchedOptions.length - visibleOptions.length }} 项，请输入关键词继续查找</div>
        <div class="panel-footer">
          <div class="clear-actions">
            <el-button link :disabled="!hasActiveFilter" @click="clearFilter">清除此列</el-button>
            <el-button v-if="filterCount" link type="danger" @click="clearAllFilters">清除全部 {{ filterCount }} 列</el-button>
          </div>
          <el-button type="primary" size="small" @click="applyFilter">应用</el-button>
        </div>
      </div>
    </el-popover>
  </div>
</template>

<script setup lang="ts">
import { computed, inject, reactive, ref, watch } from 'vue'
import { ArrowDown as SortDown, ArrowDownUp as Sort, ArrowUp as SortUp, Filter } from '@lucide/vue'
import { ENHANCED_TABLE_CONTEXT, type TableSortOrder } from './enhancedTableContext'
import { hasNumericFilter, numericComparisonOptions as numericOperators, type NumericFilter } from '../utils/tableFilters'

type FilterOption = { label: string; value: string; count: number }
const props = withDefaults(defineProps<{ label: string; columnKey: string; options?: FilterOption[]; loadOptions?: () => FilterOption[]; numeric?: boolean }>(), { numeric: false, options: () => [] })
const context = inject(ENHANCED_TABLE_CONTEXT)
const visible = ref(false)
const options = computed(() => visible.value ? (props.loadOptions ? props.loadOptions() : props.options) : [])
const query = ref('')
const draft = ref<string[]>([])
const activeFilter = computed(() => context?.filters.value[props.columnKey])
const activeValues = computed(() => Array.isArray(activeFilter.value) ? activeFilter.value : [])
const numericDraft = reactive<NumericFilter>({ operator: 'gte', value: null, value2: null, values: [] })
const hasActiveFilter = computed(() => props.numeric ? hasNumericFilter(activeFilter.value as NumericFilter) : activeValues.value.length > 0)
const filterCount = computed(() => context?.filterCount.value || 0)
const sortOrder = computed(() => context?.sort.value.prop === props.columnKey ? context.sort.value.order : null)
const sortTitle = computed(() => sortOrder.value === 'ascending' ? '当前升序，点击切换为降序' : sortOrder.value === 'descending' ? '当前降序，点击取消排序' : '点击升序排列')
const matchedOptions = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  return keyword ? options.value.filter(item => item.label.toLowerCase().includes(keyword) || item.value.toLowerCase().includes(keyword)) : options.value
})
const visibleOptions = computed(() => matchedOptions.value.slice(0, 200))
const hasNumericRange = computed(() => numericDraft.operator === 'between'
  ? numericDraft.value != null || numericDraft.value2 != null
  : numericDraft.value != null || numericDraft.min != null || numericDraft.max != null)

watch(visible, opened => {
  if (opened) {
    draft.value = [...activeValues.value]; query.value = ''
    if (props.numeric) Object.assign(numericDraft, { operator: 'gte', value: null, value2: null, values: [] }, activeFilter.value || {}, { values: [...((activeFilter.value as NumericFilter)?.values || [])] })
  }
})

function setSort(order: TableSortOrder) { context?.setSort(props.columnKey, order) }
function cycleSort() { setSort(sortOrder.value === null ? 'ascending' : sortOrder.value === 'ascending' ? 'descending' : null) }
function applyFilter() { context?.setFilter(props.columnKey, props.numeric ? { ...numericDraft } : [...draft.value]); visible.value = false }
function clearFilter() { draft.value = []; Object.assign(numericDraft, { operator: 'gte', value: null, value2: null, values: [] }); context?.setFilter(props.columnKey, props.numeric ? {} : []); visible.value = false }
function clearAllFilters() { context?.clearFilters(); visible.value = false }
</script>

<style scoped>
.enhanced-column-header{width:100%;min-width:0;display:flex;align-items:center;flex-wrap:nowrap;gap:5px;overflow:hidden}.sort-button{min-width:0;flex:1;display:flex;align-items:center;flex-wrap:nowrap;gap:5px;padding:3px 0;border:0;background:transparent;color:light-dark(#34445b, var(--app-text));font:inherit;font-weight:600;text-align:left;cursor:pointer;overflow:hidden;white-space:nowrap}.sort-button span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;word-break:keep-all}.sort-button .el-icon{flex:0 0 15px;color:light-dark(#a2afbf, var(--app-muted));font-size:14px}.sort-button:hover,.sort-button .el-icon.active{color:light-dark(var(--app-accent), var(--app-link))}.filter-button{position:relative;width:22px;height:22px;flex:0 0 22px;display:inline-flex;align-items:center;justify-content:center;padding:0;border:1px solid light-dark(#cfdae8, var(--app-border));border-radius:5px;background:light-dark(#fff, var(--app-surface));color:light-dark(#75869c, var(--app-muted));cursor:pointer}.filter-button:focus{outline:0}.filter-button:focus-visible{border-color:light-dark(#4b83c2, var(--app-link));box-shadow:0 0 0 2px light-dark(#dbeaff, var(--app-border))}.filter-button:hover,.filter-button.active{border-color:light-dark(#4b83c2, var(--app-link));background:light-dark(#edf5ff, var(--app-surface));color:light-dark(var(--app-accent), var(--app-link))}.filter-button .el-icon{font-size:13px}.filter-button b{position:absolute;right:-5px;top:-6px;min-width:14px;height:14px;padding:0 3px;border-radius:7px;background:var(--app-accent);color:var(--app-on-accent);font-size:9px;line-height:14px;font-weight:600}.sort-actions{display:grid;grid-template-columns:1fr 1fr 1.2fr;gap:6px;margin-bottom:10px}.sort-actions button{height:30px;display:flex;align-items:center;justify-content:center;gap:4px;border:1px solid light-dark(#d8e1ec, var(--app-border));border-radius:5px;background:light-dark(#fff, var(--app-surface));color:light-dark(#53667d, var(--app-muted));cursor:pointer}.sort-actions button:hover,.sort-actions button.active{border-color:light-dark(#4b83c2, var(--app-link));background:light-dark(#edf5ff, var(--app-surface));color:light-dark(var(--app-accent), var(--app-link))}.sort-actions button:disabled{opacity:.45;cursor:default}.numeric-condition{display:grid;grid-template-columns:115px 1fr;gap:8px}.numeric-condition>.el-select,.numeric-condition>.el-input-number{width:100%}.numeric-condition>.el-input-number:last-child{grid-column:2}.filter-section-title{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin-bottom:8px}.filter-section-title strong{color:light-dark(#344a64, var(--app-link));font-size:13px}.filter-section-title span{color:light-dark(#8a97a8, var(--app-muted));font-size:11px}.numeric-values-section{margin-top:14px;padding-top:12px;border-top:1px solid light-dark(#e4eaf1, var(--app-border))}.numeric-values-section>.el-input{width:100%}.value-list{display:flex;flex-direction:column;align-items:stretch;max-height:270px;overflow:auto;margin-top:8px;border-top:1px solid light-dark(#edf1f5, var(--app-border))}.numeric-value-list{max-height:205px}.value-list .el-checkbox{height:auto;margin:0;padding:7px 2px;border-bottom:1px solid light-dark(#f0f3f7, var(--app-border))}.value-list .el-checkbox :deep(.el-checkbox__label){min-width:0;width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px}.value-list span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.value-list small{color:light-dark(#8b98a9, var(--app-muted))}.option-limit,.empty-options{padding-top:8px;color:light-dark(#8b98a9, var(--app-muted));font-size:12px}.intersection-note{display:block;margin-top:8px;color:light-dark(#6e7e92, var(--app-muted))}.panel-footer{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px;padding-top:9px;border-top:1px solid light-dark(#edf1f5, var(--app-border))}.clear-actions{min-width:0;display:flex;align-items:center;gap:2px;flex-wrap:wrap}.clear-actions .el-button+.el-button{margin-left:0}
</style>

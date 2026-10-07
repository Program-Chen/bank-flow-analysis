import { computed, defineComponent, h, provide, ref } from 'vue'
import { ElTable as BaseElTable } from 'element-plus'
import { ENHANCED_TABLE_CONTEXT, type TableSortOrder } from './enhancedTableContext'
import {
  compareTableValues,
  filterTableRows,
  hasTableFilterValue,
  tableValueAt,
  type TableFilterValue,
} from '../utils/tableFilters'

export default defineComponent({
  name: 'EnhancedTable',
  inheritAttrs: false,
  props: {
    data: { type: Array, default: () => [] },
  },
  setup(props, { attrs, slots, expose }) {
    const innerTable = ref<any>()
    const data = computed(() => props.data as any[])
    const filters = ref<Record<string, TableFilterValue>>({})
    const sort = ref<{ prop: string; order: TableSortOrder }>({ prop: '', order: null })
    const setFilter = (prop: string, values: TableFilterValue) => {
      filters.value = { ...filters.value, [prop]: values }
    }
    const filterCount = computed(() => Object.values(filters.value).filter(hasTableFilterValue).length)
    const clearFilters = (...args: any[]) => {
      filters.value = {}
      innerTable.value?.clearFilter?.(...args)
    }
    const setSort = (prop: string, order: TableSortOrder) => {
      sort.value = { prop: order ? prop : '', order }
      innerTable.value?.clearSort?.()
    }
    const rowsForOptions = (excludedProp: string) => filterTableRows(data.value, filters.value, { excludedKey: excludedProp })
    const displayedData = computed(() => {
      const rows = filterTableRows(data.value, filters.value)
      if (!sort.value.order || !sort.value.prop) return rows
      const direction = sort.value.order === 'ascending' ? 1 : -1
      return [...rows].sort((left, right) => direction * compareTableValues(tableValueAt(left, sort.value.prop), tableValueAt(right, sort.value.prop)))
    })
    provide(ENHANCED_TABLE_CONTEXT, { data, filters, filterCount, sort, rowsForOptions, clearFilters, setFilter, setSort })
    expose({
      clearFilter: clearFilters,
      clearSelection: (...args: any[]) => innerTable.value?.clearSelection?.(...args),
      clearSort: (...args: any[]) => { sort.value = { prop: '', order: null }; innerTable.value?.clearSort?.(...args) },
      getSelectionRows: (...args: any[]) => innerTable.value?.getSelectionRows?.(...args),
      setCurrentRow: (...args: any[]) => innerTable.value?.setCurrentRow?.(...args),
      sort: (prop: string, order: TableSortOrder) => setSort(prop, order),
      toggleAllSelection: (...args: any[]) => innerTable.value?.toggleAllSelection?.(...args),
      toggleRowExpansion: (...args: any[]) => innerTable.value?.toggleRowExpansion?.(...args),
      toggleRowSelection: (...args: any[]) => innerTable.value?.toggleRowSelection?.(...args),
    })
    return () => h(BaseElTable as any, { ...attrs, ref: innerTable, data: displayedData.value }, slots)
  },
})

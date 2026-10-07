import type { ComputedRef, InjectionKey, Ref } from 'vue'
import type { TableFilterValue } from '../utils/tableFilters'

export type TableSortOrder = 'ascending' | 'descending' | null

export interface EnhancedTableContext {
  data: ComputedRef<any[]>
  filters: Ref<Record<string, TableFilterValue>>
  filterCount: ComputedRef<number>
  sort: Ref<{ prop: string; order: TableSortOrder }>
  rowsForOptions: (prop: string) => any[]
  clearFilters: () => void
  setFilter: (prop: string, values: TableFilterValue) => void
  setSort: (prop: string, order: TableSortOrder) => void
}

export const ENHANCED_TABLE_CONTEXT: InjectionKey<EnhancedTableContext> = Symbol('enhanced-table-context')

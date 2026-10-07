export type NumericOperator = 'gt' | 'eq' | 'lt' | 'gte' | 'lte' | 'between'

export const numericComparisonOptions: Array<{ label: string; value: NumericOperator }> = [
  { label: '大于', value: 'gt' }, { label: '等于', value: 'eq' }, { label: '小于', value: 'lt' },
  { label: '大于等于', value: 'gte' }, { label: '小于等于', value: 'lte' }, { label: '区间', value: 'between' },
]

export interface NumericFilter {
  operator?: NumericOperator
  value?: number | null
  value2?: number | null
  values?: string[]
  // Keep reading the old range shape so saved component state remains valid.
  min?: number | null
  max?: number | null
}

export type TableFilterValue = string | string[] | NumericFilter
export type TableFilterMode = 'select' | 'text' | 'number' | 'date'

export interface TableFilterOption {
  value: string
  label: string
  count: number
}

export function tableValueAt(row: any, path: string) {
  return path.split('.').reduce((value, key) => value?.[key], row)
}

export function normalizedTableValue(value: unknown): string {
  if (value == null || value === '') return ''
  if (Array.isArray(value)) return value.map(normalizedTableValue).filter(Boolean).join('、')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export function compareTableValues(left: unknown, right: unknown) {
  const a = normalizedTableValue(left)
  const b = normalizedTableValue(right)
  const aNumber = Number(a.replace(/,/g, ''))
  const bNumber = Number(b.replace(/,/g, ''))
  if (a !== '' && b !== '' && Number.isFinite(aNumber) && Number.isFinite(bNumber)) return aNumber - bNumber
  return a.localeCompare(b, 'zh-CN', { numeric: true })
}

export function hasNumericFilter(filter: NumericFilter | null | undefined) {
  if (!filter) return false
  const hasSelectedValues = Array.isArray(filter.values) && filter.values.length > 0
  if (filter.operator === 'between') return hasSelectedValues || filter.value != null || filter.value2 != null
  if (filter.operator) return hasSelectedValues || filter.value != null
  return hasSelectedValues || filter.min != null || filter.max != null
}

export function matchesNumericFilter(rawValue: unknown, filter: NumericFilter | null | undefined) {
  if (!hasNumericFilter(filter)) return true
  const rawText = String(rawValue ?? '').replace(/,/g, '').trim()
  const value = Number(rawText)
  if (!rawText || !Number.isFinite(value) || !filter) return false

  if (filter.values?.length) {
    const selected = filter.values.some(item => {
      const candidate = Number(String(item).replace(/,/g, '').trim())
      return String(item).trim() !== '' && Number.isFinite(candidate) && Math.abs(value - candidate) < 0.000001
    })
    if (!selected) return false
  }

  if (!filter.operator) {
    return (filter.min == null || value >= Number(filter.min)) && (filter.max == null || value <= Number(filter.max))
  }

  if (filter.operator === 'between') {
    if (filter.value == null) return filter.value2 == null || value <= filter.value2
    if (filter.value2 == null) return value >= filter.value
    return value >= Math.min(filter.value, filter.value2) && value <= Math.max(filter.value, filter.value2)
  }
  const target = Number(filter.value)
  if (filter.value == null || !Number.isFinite(target)) return true
  if (filter.operator === 'gt') return value > target
  if (filter.operator === 'gte') return value >= target
  if (filter.operator === 'lt') return value < target
  if (filter.operator === 'lte') return value <= target
  if (filter.operator === 'eq') return Math.abs(value - target) < 0.000001
  return true
}

export function hasTableFilterValue(filter: TableFilterValue | null | undefined) {
  if (Array.isArray(filter)) return filter.length > 0
  if (typeof filter === 'string') return filter.trim().length > 0
  return hasNumericFilter(filter)
}

export function matchesTableFilter(rawValue: unknown, filter: TableFilterValue | null | undefined, mode?: TableFilterMode) {
  if (!hasTableFilterValue(filter)) return true
  if (mode === 'number' || (filter != null && typeof filter === 'object' && !Array.isArray(filter))) {
    return matchesNumericFilter(rawValue, filter as NumericFilter)
  }
  const rawValues = Array.isArray(rawValue) ? rawValue.map(normalizedTableValue) : [normalizedTableValue(rawValue)]
  if (mode === 'date' && Array.isArray(filter)) {
    const value = rawValues[0]?.slice(0, 10) || ''
    return (!filter[0] || value >= filter[0]) && (!filter[1] || value <= filter[1])
  }
  if (Array.isArray(filter)) return rawValues.some(value => filter.includes(value))
  const query = String(filter || '').trim().toLocaleLowerCase('zh-CN')
  return rawValues.some(value => value.toLocaleLowerCase('zh-CN').includes(query))
}

interface FilterRowsOptions<Row> {
  excludedKey?: string
  modes?: Record<string, TableFilterMode>
  valueResolver?: (row: Row, key: string) => unknown
}

export function filterTableRows<Row>(rows: Row[], filters: Record<string, TableFilterValue>, options: FilterRowsOptions<Row> = {}) {
  const predicates = Object.entries(filters)
    .filter(([key, filter]) => key !== options.excludedKey && hasTableFilterValue(filter))
    .map(([key, filter]) => {
      const path = key.split('.')
      const resolve = options.valueResolver
        ? (row: Row) => options.valueResolver!(row, key)
        : (row: Row) => path.reduce<any>((value, part) => value?.[part], row)
      return (row: Row) => matchesTableFilter(resolve(row), filter, options.modes?.[key])
    })
  return predicates.length ? rows.filter(row => predicates.every(matches => matches(row))) : rows
}

interface BuildOptions<Row> extends FilterRowsOptions<Row> {
  mode?: TableFilterMode
  label?: (value: string) => string
  limit?: number
  includeBlank?: boolean
}

export function buildTableFilterOptions<Row>(rows: Row[], key: string, options: BuildOptions<Row> = {}): TableFilterOption[] {
  const counts = new Map<string, number>()
  for (const row of rows) {
    const raw = options.valueResolver ? options.valueResolver(row, key) : tableValueAt(row, key)
    const values = Array.isArray(raw) ? raw : [raw]
    for (const item of values) {
      const value = normalizedTableValue(item).trim()
      if (!value && !options.includeBlank) continue
      if (options.mode === 'number' && (!value || !Number.isFinite(Number(value.replace(/,/g, ''))))) continue
      counts.set(value, (counts.get(value) || 0) + 1)
    }
  }
  const entries = [...counts.entries()].sort((a, b) => options.mode === 'number'
    ? Number(a[0].replace(/,/g, '')) - Number(b[0].replace(/,/g, ''))
    : b[1] - a[1] || a[0].localeCompare(b[0], 'zh-CN', { numeric: true }))
  return entries.slice(0, options.limit ?? 1000).map(([value, count]) => ({
    value,
    label: options.label?.(value) || value || '空白',
    count,
  }))
}

export function isNumericColumn(prop: string) {
  if (!prop || /date|time|year|month|phone|number|account|id$/i.test(prop)) return false
  return /(^|_)(income|expense|amount|balance|count|score|ratio|percentage|total|net|max|min)(_|$)/i.test(prop)
    || ['income', 'expense', 'coverage', 'progress'].includes(prop)
}

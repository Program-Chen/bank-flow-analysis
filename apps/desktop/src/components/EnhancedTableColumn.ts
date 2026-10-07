import { computed, defineComponent, h, inject, useAttrs } from 'vue'
import { ElTableColumn as BaseElTableColumn } from 'element-plus'
import { ENHANCED_TABLE_CONTEXT } from './enhancedTableContext'
import EnhancedColumnHeader from './EnhancedColumnHeader.vue'
import { buildTableFilterOptions, isNumericColumn } from '../utils/tableFilters'
import { transactionStatusLabels } from '../utils/labels'

const LABEL_PROP_MAP: Record<string, string> = {
  创建时间: 'created_at', 导入时间: 'created_at', 更新时间: 'updated_at', 保存时间: 'created_at',
  开始时间: 'created_at', 结束时间: 'finished_at', 日期: 'transaction_date', 交易日期: 'transaction_date',
  项目: 'project_name', 类型: 'result_type', 金额: 'transaction_amount', 账户数: 'account_count',
  涉及账户: 'involved_accounts', 生成时间: 'created_at', 合并时间: 'created_at',
}

const FILTER_VALUE_LABELS: Record<string, Record<string, string>> = {
  result_type: { transaction: '交易', project: '项目' },
  verification_status: transactionStatusLabels,
  risk_level: { critical: '优先核查', high: '重点核查', medium: '需要核查', low: '信息提示' },
  review_status: { pending: '待核查', reviewed: '已确认', excluded: '已排除' },
  import_status: { registered: '已登记', parsed: '已解析', needs_review: '待复核', failed: '解析失败', deleted: '已删除' },
}

export default defineComponent({
  name: 'EnhancedTableColumn',
  inheritAttrs: false,
  setup(_, { slots }) {
    const attrs = useAttrs() as Record<string, any>
    const context = inject(ENHANCED_TABLE_CONTEXT)
    const tableData = context?.data || computed(() => [] as any[])
    const effectiveProp = computed(() => String(attrs.prop || LABEL_PROP_MAP[String(attrs.label || '')] || ''))
    const isDataColumn = computed(() => Boolean(effectiveProp.value) && !attrs.type && attrs.label !== '操作' && attrs['auto-enhance'] !== false)
    const filterOptions = computed(() => {
      if (!isDataColumn.value || slots.header || attrs.filters !== undefined) return []
      const optionRows = context?.rowsForOptions(effectiveProp.value) || tableData.value
      return buildTableFilterOptions(optionRows, effectiveProp.value, {
        includeBlank: true,
        mode: isNumericColumn(effectiveProp.value) ? 'number' : undefined,
        label: value => FILTER_VALUE_LABELS[effectiveProp.value]?.[value] || value || '空白',
      })
    })
    const columnAttrs = computed(() => {
      const output: Record<string, any> = { ...attrs }
      if (!isDataColumn.value) return output
      // 排序和筛选控件需要稳定空间。列太窄时宁可横向滚动，也不能把表头压成单字或省略号。
      const headerLabel = slots.header ? String(attrs.label || '') : String(attrs.label || effectiveProp.value)
      const headerMinimum = Math.max(slots.header ? 134 : 82, Array.from(headerLabel).length * 14 + 50)
      if (output.width != null && Number.isFinite(Number(output.width))) output.width = Math.max(Number(output.width), headerMinimum)
      else if (output.minWidth != null && Number.isFinite(Number(output.minWidth))) output.minWidth = Math.max(Number(output.minWidth), headerMinimum)
      if (!output.prop) output.prop = effectiveProp.value
      if (slots.header) {
        if (output.sortable === undefined) output.sortable = true
      } else if (output.filters === undefined) {
        output.sortable = false
        delete output.sortMethod
      }
      return output
    })
    return () => {
      const mergedSlots = slots.header || !isDataColumn.value || attrs.filters !== undefined
        ? slots
        : {
            ...slots,
            header: () => h(EnhancedColumnHeader, {
              label: String(attrs.label || effectiveProp.value),
              columnKey: effectiveProp.value,
              loadOptions: () => filterOptions.value,
              numeric: isNumericColumn(effectiveProp.value),
            }),
          }
      return h(BaseElTableColumn, columnAttrs.value, mergedSlots)
    }
  },
})

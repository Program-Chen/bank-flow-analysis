<template>
  <div class="statistics-page">
    <div class="page-header">
      <div>
        <h2>{{ pageTitle('/statistics') }}</h2>
        <p class="muted">{{ currentScopeLabel }}</p>
      </div>
      <div class="header-actions">
        <el-select v-model="savedFilterId" clearable placeholder="常用筛选" @change="applySavedFilter"><el-option v-for="item in savedFilters" :key="item.id" :label="item.filter_name" :value="item.id" /></el-select>
        <el-tooltip content="删除当前筛选"><el-button :icon="Delete" aria-label="删除当前筛选" :disabled="!savedFilterId" @click="removeSavedFilter" /></el-tooltip>
        <el-tooltip content="保存当前筛选"><el-button :icon="CollectionTag" aria-label="保存当前筛选" @click="saveCurrentFilter" /></el-tooltip>
        <el-tooltip content="保存分析快照"><el-button :icon="Camera" aria-label="保存分析快照" @click="saveCurrentSnapshot" /></el-tooltip>
        <el-tooltip content="导出当前统计"><el-button :icon="Download" aria-label="导出当前统计" :loading="exporting" @click="exportCurrent" /></el-tooltip>
        <el-tooltip content="刷新统计"><el-button :icon="Refresh" aria-label="刷新统计" :loading="loading" @click="loadAll" /></el-tooltip>
      </div>
    </div>

    <div class="scope-band">
      <el-button v-if="compact" class="scope-toggle" :aria-expanded="scopeFiltersOpen" aria-controls="statistics-scope-form" @click="scopeFiltersOpen = !scopeFiltersOpen">
        {{ scopeFiltersOpen ? '收起范围筛选' : '筛选统计范围' }}
      </el-button>
      <el-form v-show="!compact || scopeFiltersOpen" id="statistics-scope-form" inline>
        <el-form-item label="项目">
          <el-select v-model="projectId" filterable @change="handleProjectChange">
            <el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="分析范围">
          <el-segmented v-model="scopeType" :options="scopeOptions" @change="handleScopeTypeChange" />
        </el-form-item>
        <el-form-item v-if="scopeType === 'person'" label="人员">
          <el-select v-model="scopeId" filterable placeholder="选择人员" @change="loadAll">
            <el-option v-for="person in people" :key="person.person_id" :label="`${person.person_name}（${person.account_count}个账户）`" :value="person.person_id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="scopeType === 'account'" label="银行账户">
          <el-select v-model="scopeId" filterable placeholder="选择账户" @change="loadAll">
            <el-option v-for="account in accounts" :key="account.account_number" :value="account.account_number">
              <span>{{ account.account_name || '未识别户名' }} · {{ account.account_number }}</span>
              <small class="account-option">{{ account.account_type_label || '账户类型待确认' }}</small>
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="日期">
          <DateRangeField v-model="dateRange" @change="loadAll" />
        </el-form-item>
        <el-form-item label="方向">
          <el-segmented v-model="direction" :options="directionOptions" @change="loadAll" />
        </el-form-item>
      </el-form>
      <div class="scope-status">
        <div><span>当前范围</span><strong>{{ currentScopeLabel }}</strong></div>
        <div><span>有效流水</span><strong>{{ transactionCount.toLocaleString('zh-CN') }} 笔</strong></div>
        <div v-if="dateRange?.length"><span>统计期间</span><strong>{{ dateRange[0] }} 至 {{ dateRange[1] }}</strong></div>
        <el-tag v-if="direction" effect="plain">{{ direction === 'income' ? '仅收入' : '仅支出' }}</el-tag>
      </div>
      <div v-if="selectedAccount" class="scope-evidence">
        <el-tag effect="plain">{{ selectedAccount.account_type_label }}</el-tag>
        <span>{{ selectedAccount.account_type_basis }}</span>
        <span>归属：{{ selectedAccount.owner_name || selectedAccount.account_name || '待识别' }}</span>
        <el-button link :type="selectedAccount.ownership_status === 'verified' ? 'success' : selectedAccount.ownership_status === 'rejected' ? 'danger' : 'warning'" @click="openOwnership(selectedAccount)">{{ ownershipLabel(selectedAccount.ownership_status) }}</el-button>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="analysis-tabs" @tab-change="handleTabChange">
      <el-tab-pane label="字段统计" name="field">
        <div class="analysis-toolbar">
          <div class="dimension-select"><span>统计维度</span><el-select v-model="fieldKey" filterable placeholder="选择统计字段" @change="loadFieldStatistics">
              <el-option-group v-for="group in fieldGroups" :key="group.category" :label="group.category">
                <el-option v-for="field in group.fields" :key="field.key" :label="`${field.label} · ${coverageText(field.coverage)}`" :value="field.key" :disabled="!field.available" />
              </el-option-group>
            </el-select></div>
          <div class="toolbar-options">
            <el-checkbox v-if="isCounterpartyField" v-model="includeInternal" @change="loadFieldStatistics">内部账户</el-checkbox>
            <el-checkbox v-if="isCounterpartyField" v-model="includePlatform" @change="loadFieldStatistics">支付/现金渠道</el-checkbox>
            <el-checkbox v-model="includeUnknown" @change="loadFieldStatistics">缺失数据</el-checkbox>
          </div>
          <span class="field-description">{{ selectedField?.description }}</span>
        </div>
        <el-alert v-if="fieldNotice" :title="fieldNotice" type="info" :closable="false" show-icon />
        <StatisticsContent v-if="activeTab === 'field'" :items="fieldItems" :summary="fieldSummary" :loading="loading" chart-mode="field" @row-click="openFieldDrilldown" />
      </el-tab-pane>

      <el-tab-pane label="时间分析" name="time">
        <div class="analysis-toolbar">
          <el-segmented v-model="granularity" :options="timeOptions" @change="loadTimeStatistics" />
          <span class="field-description">星期与周末只用于观察交易习惯，不会单独形成风险结论。</span>
        </div>
        <el-alert v-if="timeNotice" :title="timeNotice" type="warning" :closable="false" show-icon />
        <StatisticsContent v-if="activeTab === 'time'" :items="timeItems" :summary="timeSummary" :loading="loading" chart-mode="time" @row-click="openTimeDrilldown" />
      </el-tab-pane>

      <el-tab-pane label="数据完整率" name="quality">
        <div class="quality-summary">
          <div><span>当前范围流水</span><strong>{{ transactionCount.toLocaleString('zh-CN') }}</strong></div>
          <div><span>有数据字段</span><strong>{{ availableFields.length }} / {{ fields.length }}</strong></div>
          <div><span>高完整率字段</span><strong>{{ highCoverageCount }}</strong></div>
          <div><span>无数据字段</span><strong class="warning-text">{{ unavailableCount }}</strong></div>
        </div>
        <el-alert :title="catalogNotice" type="info" :closable="false" show-icon />
        <div v-if="qualityFilterCount" class="filter-state-bar">
          <span>当前已筛选 {{ qualityFilterCount }} 列，显示 {{ filteredCoverageFields.length }} / {{ fields.length }} 个字段</span>
          <el-button link type="primary" @click="clearQualityFilters">清除全部筛选</el-button>
        </div>
        <el-table :data="filteredCoverageFields" border stripe height="calc(100vh - 390px)" v-loading="loading">
          <el-table-column prop="category" width="125" sortable><template #header><TableColumnFilter label="分类" mode="select" :load-options="() => qualityOptions('category')" v-model="qualityFilters.category" /></template></el-table-column>
          <el-table-column prop="label" min-width="165" sortable><template #header><TableColumnFilter label="字段" mode="select" :load-options="() => qualityOptions('label')" v-model="qualityFilters.label" /></template></el-table-column>
          <el-table-column prop="description" min-width="280" sortable><template #header><TableColumnFilter label="用途" mode="select" :load-options="() => qualityOptions('description')" v-model="qualityFilters.description" /></template></el-table-column>
          <el-table-column prop="filled_count" width="125" sortable><template #header><TableColumnFilter label="有数据" mode="number" :load-options="() => qualityNumericOptions('filled_count', 0)" v-model="qualityFilters.filled_count" /></template><template #default="{ row }">{{ row.filled_count.toLocaleString('zh-CN') }} 笔</template></el-table-column>
          <el-table-column prop="missing_count" width="125" sortable><template #header><TableColumnFilter label="缺失" mode="number" :load-options="() => qualityNumericOptions('missing_count', 0)" v-model="qualityFilters.missing_count" /></template><template #default="{ row }">{{ row.missing_count.toLocaleString('zh-CN') }} 笔</template></el-table-column>
          <el-table-column prop="coverage" min-width="240" sortable>
            <template #header><TableColumnFilter label="完整率（%）" mode="number" :load-options="() => qualityNumericOptions('coverage', 1)" v-model="qualityFilters.coverage" /></template>
            <template #default="{ row }"><div class="coverage-cell"><el-progress :percentage="Math.round(row.coverage * 100)" :status="coverageStatus(row.coverage)" /><span>{{ coverageLevel(row.coverage) }}</span></div></template>
          </el-table-column>
          <el-table-column min-width="210" sortable :sort-by="coverageAdviceSort"><template #header><TableColumnFilter label="处理建议" mode="select" :load-options="() => qualityOptions('advice')" v-model="qualityFilters.advice" /></template><template #default="{ row }">{{ coverageAdvice(row) }}</template></el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-drawer v-model="drilldownVisible" :title="drilldownTitle" size="78%" class="app-detail-drawer" destroy-on-close>
      <div class="drawer-scroll-body drawer-data-layout">
      <div class="drawer-summary">
        <span>共 {{ drilldownTotal.toLocaleString('zh-CN') }} 笔，已加载 {{ drilldownItems.length.toLocaleString('zh-CN') }} 笔<span v-if="drilldownDisplayedItems.length !== drilldownItems.length">，筛选后 {{ drilldownDisplayedItems.length.toLocaleString('zh-CN') }} 笔</span>。先展示部分明细，需要时再继续加载。</span>
        <div class="drawer-summary-actions">
          <el-button v-if="drilldownFilterCount" link type="primary" @click="clearDrilldownFilters">清除 {{ drilldownFilterCount }} 列筛选</el-button>
          <el-button v-if="drilldownItems.length < drilldownTotal" :loading="drilldownLoading" @click="loadMoreDrilldown">继续加载 {{ Math.min(500, drilldownTotal - drilldownItems.length).toLocaleString('zh-CN') }} 笔</el-button>
          <el-button v-if="drilldownItems.length < drilldownTotal" type="primary" plain :loading="drilldownLoadingAll" @click="loadAllDrilldown">加载全部</el-button>
        </div>
      </div>
      <el-skeleton v-if="drilldownLoading && !drilldownItems.length" :rows="10" animated />
      <el-auto-resizer v-else><template #default="{width,height}"><el-table-v2 :columns="drilldownColumns" :data="drilldownDisplayedItems" :width="width" :height="height" :row-height="48" :row-event-handlers="drilldownRowEvents" fixed /></template></el-auto-resizer>
      </div>
    </el-drawer>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="projectId" :transaction="evidenceTransaction"/>
    <AccountOwnershipDialog v-model="ownershipVisible" :project-id="projectId" :account="ownershipTarget" @updated="ownershipUpdated" />
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { useCompactViewport } from '../../utils/useCompactViewport'
import { computed, defineComponent, h, nextTick, onBeforeUnmount, onMounted, reactive, ref, resolveComponent, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Bookmark as CollectionTag, Camera, Download, RefreshCw as Refresh, Trash2 as Delete } from '@lucide/vue'
import { useRoute } from 'vue-router'
import { BarChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { init as initChart, use as useCharts, type ECharts } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import TableColumnFilter from '../../components/TableColumnFilter.vue'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import AccountOwnershipDialog from '../../components/AccountOwnershipDialog.vue'
import DateRangeField from '../../components/DateRangeField.vue'
import { buildTableFilterOptions, compareTableValues, filterTableRows, hasTableFilterValue } from '../../utils/tableFilters'
import {
  deleteAnalysisFilter, downloadStatistics, fetchFieldStatistics, fetchPersonSummaries, fetchProjects, fetchSavedAnalysisFilters,
  fetchStatisticsCatalog, fetchStatisticsDrilldown, fetchTimeStatistics, fetchTransactionAccounts,
  saveAnalysisFilter, saveAnalysisSnapshot
} from '../../api/projects'
import type { AnalysisFieldCoverage, Project, StatisticsRow, StatisticsScope, TransactionAccount, TransactionPreview } from '../../types/project'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { apiErrorText, formatAmount as money } from '../../utils/display'

useCharts([BarChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const projects = ref<Project[]>([])
const route = useRoute()
const compact = useCompactViewport()
const scopeFiltersOpen = ref(false)
const accounts = ref<TransactionAccount[]>([])
const people = ref<any[]>([])
const projectId = ref('')
const scopeType = ref<'project' | 'person' | 'account'>('project')
const scopeId = ref('')
const dateRange = ref<string[]>([])
const direction = ref<'' | 'income' | 'expense'>('')
const activeTab = ref('field')
const fields = ref<AnalysisFieldCoverage[]>([])
const transactionCount = ref(0)
const catalogNotice = ref('')
const fieldKey = ref('counterparty_name')
const fieldItems = ref<StatisticsRow[]>([])
const fieldSummary = ref<Record<string, string | number>>({})
const fieldNotice = ref('')
const includeUnknown = ref(false)
const includeInternal = ref(false)
const includePlatform = ref(false)
const granularity = ref('month')
const timeItems = ref<StatisticsRow[]>([])
const timeSummary = ref<Record<string, string | number>>({})
const timeNotice = ref('')
const loading = ref(false)
const exporting = ref(false)
const savedFilters = ref<any[]>([])
const savedFilterId = ref('')
const drilldownVisible = ref(false)
const drilldownLoading = ref(false)
const drilldownItems = ref<TransactionPreview[]>([])
const drilldownTotal = ref(0)
const drilldownTitle = ref('对应流水')
const drilldownLoadingAll = ref(false)
const drilldownQuery = ref<StatisticsScope & { field_key?: string; value?: string; granularity?: string; include_unknown?: boolean; include_internal?: boolean; include_platform?: boolean }>({scope_type:'project'})
const drilldownFilters=reactive<Record<string,any>>({transaction_date:[],transaction_time:[],account_name:[],account_number:[],income_amount:{},expense_amount:{},balance:{},counterparty_name:[],counterparty_account:[],transaction_summary:[],source:[]})
const drilldownSort=ref<{prop:string;order:'ascending'|'descending'|null}>({prop:'',order:null})
const ownershipVisible=ref(false);const ownershipTarget=ref<any>(null)
function ownershipLabel(status?:string){return status==='verified'?'归属已确认，可修改':status==='rejected'?'错误归属已排除':status==='unresolved'?'所有人待识别':'归属待核实，点击处理'}
function openOwnership(account:any){if(!account?.account_id)return ElMessage.warning('该账户尚未建立账户档案，请先在文件导入中完成解析');ownershipTarget.value=account;ownershipVisible.value=true}
async function ownershipUpdated(){accounts.value=await fetchTransactionAccounts(projectId.value);await loadAll()}
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
function openEvidence(row:TransactionPreview){evidenceTransaction.value=row;evidenceVisible.value=true}
const drilldownRowEvents={onClick:({rowData}:any)=>openEvidence(rowData)}
let drilldownRequestId=0
let statisticsRequestId=0
function drilldownValue(row:any,key:string){return key==='source'?`文件 ${shortId(row.source_file_id)} · 页 ${row.source_page||'-'} · 行 ${row.source_row||'-'}`:row[key]}
function setDrilldownSort(prop:string,order:'ascending'|'descending'|null){drilldownSort.value={prop:order?prop:'',order}}
const drilldownFilterModes={transaction_date:'date',income_amount:'number',expense_amount:'number',balance:'number'} as const
function drilldownRowsForOptions(excludedKey:string){return filterTableRows(drilldownItems.value,drilldownFilters,{excludedKey,modes:drilldownFilterModes,valueResolver:drilldownValue})}
function drilldownOptions(key:string,mode:'select'|'number'|'date'){
  if(mode==='date')return[]
  return buildTableFilterOptions(drilldownRowsForOptions(key),key,{mode,valueResolver:drilldownValue,includeBlank:true,label:value=>mode==='number'?Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}):value||'空白'})
}
function drilldownHeader(label:string,key:string,mode:'select'|'number'|'date'='select'){return ()=>h(TableColumnFilter,{label,mode,loadOptions:()=>drilldownOptions(key,mode),manualSort:true,sortOrder:drilldownSort.value.prop===key?drilldownSort.value.order:null,modelValue:drilldownFilters[key],'onUpdate:modelValue':(value:any)=>drilldownFilters[key]=value,onSortChange:(order:any)=>setDrilldownSort(key,order)})}
const drilldownColumns = [
  {key:'transaction_date',dataKey:'transaction_date',title:'日期',width:130,fixed:true,headerCellRenderer:drilldownHeader('日期','transaction_date','date')},
  {key:'transaction_time',dataKey:'transaction_time',title:'时间',width:120,headerCellRenderer:drilldownHeader('时间','transaction_time')},
  {key:'account_name',dataKey:'account_name',title:'本方户名',width:175,headerCellRenderer:drilldownHeader('本方户名','account_name')},
  {key:'account_number',dataKey:'account_number',title:'本方账号',width:205,headerCellRenderer:drilldownHeader('本方账号','account_number')},
  {key:'income_amount',dataKey:'income_amount',title:'收入',width:150,headerCellRenderer:drilldownHeader('收入','income_amount','number'),cellRenderer:({cellData}:any)=>h('span',{class:'income'},money(cellData))},
  {key:'expense_amount',dataKey:'expense_amount',title:'支出',width:150,headerCellRenderer:drilldownHeader('支出','expense_amount','number'),cellRenderer:({cellData}:any)=>h('span',{class:'expense'},money(cellData))},
  {key:'balance',dataKey:'balance',title:'余额',width:145,headerCellRenderer:drilldownHeader('余额','balance','number')},
  {key:'counterparty_name',dataKey:'counterparty_name',title:'交易对手',width:190,headerCellRenderer:drilldownHeader('交易对手','counterparty_name')},
  {key:'counterparty_account',dataKey:'counterparty_account',title:'对方账号',width:205,headerCellRenderer:drilldownHeader('对方账号','counterparty_account')},
  {key:'transaction_summary',dataKey:'transaction_summary',title:'摘要',width:270,headerCellRenderer:drilldownHeader('摘要','transaction_summary')},
  {key:'source',title:'原始定位',width:205,headerCellRenderer:drilldownHeader('原始定位','source'),cellRenderer:({rowData}:any)=>drilldownValue(rowData,'source')},
]
const drilldownDisplayedItems=computed(()=>{
  const rows=filterTableRows(drilldownItems.value,drilldownFilters,{modes:drilldownFilterModes,valueResolver:drilldownValue})
  const {prop,order}=drilldownSort.value;if(!prop||!order)return rows
  return [...rows].sort((a:any,b:any)=>{const compared=compareTableValues(drilldownValue(a,prop),drilldownValue(b,prop));return order==='ascending'?compared:-compared})
})
const qualityFilters = reactive<Record<string, any>>({ category: [], label: [], description: [], filled_count: {}, missing_count: {}, coverage: {}, advice: [] })
const drilldownFilterCount=computed(()=>Object.values(drilldownFilters).filter(hasTableFilterValue).length)
const qualityFilterCount=computed(()=>Object.values(qualityFilters).filter(hasTableFilterValue).length)
function clearDrilldownFilters(){for(const key of Object.keys(drilldownFilters))drilldownFilters[key]=['income_amount','expense_amount','balance'].includes(key)?{}:[]}
function clearQualityFilters(){for(const key of Object.keys(qualityFilters))qualityFilters[key]=['filled_count','missing_count','coverage'].includes(key)?{}:[]}

const scopeOptions = [{ label: '整个项目', value: 'project' }, { label: '人员全部账户', value: 'person' }, { label: '单个账户', value: 'account' }]
const directionOptions = [{ label: '全部', value: '' }, { label: '收入', value: 'income' }, { label: '支出', value: 'expense' }]
const timeOptions = [{ label: '按日', value: 'day' }, { label: '按月', value: 'month' }, { label: '按年', value: 'year' }, { label: '按星期', value: 'weekday' }, { label: '工作日/周末', value: 'workday' }]
const selectedField = computed(() => fields.value.find(item => item.key === fieldKey.value))
const selectedAccount = computed(() => scopeType.value === 'account' ? accounts.value.find(item => item.account_number === scopeId.value) : undefined)
const currentScopeLabel = computed(() => {
  if (scopeType.value === 'person') {
    const person = people.value.find(item => item.person_id === scopeId.value)
    return person ? `${person.person_name}的全部账户` : '人员全部账户'
  }
  if (scopeType.value === 'account') {
    const account = accounts.value.find(item => item.account_number === scopeId.value)
    return account ? `${account.owner_name || account.account_name || '未识别户名'} · ${account.account_number}` : '单个账户'
  }
  return projects.value.find(item => item.id === projectId.value)?.project_name || '整个项目'
})
const availableFields = computed(() => fields.value.filter(item => item.available))
const highCoverageCount = computed(() => fields.value.filter(item => item.coverage >= .95).length)
const unavailableCount = computed(() => fields.value.filter(item => !item.available).length)
const isCounterpartyField = computed(() => ['counterparty_name', 'counterparty_account', 'counterparty_bank'].includes(fieldKey.value))
const fieldGroups = computed(() => {
  const grouped = new Map<string, AnalysisFieldCoverage[]>()
  fields.value.forEach(field => grouped.set(field.category, [...(grouped.get(field.category) || []), field]))
  return [...grouped.entries()].map(([category, groupFields]) => ({ category, fields: groupFields }))
})
const qualityFilterModes={filled_count:'number',missing_count:'number',coverage:'number'} as const
function qualityFilterValue(row:AnalysisFieldCoverage,field:string){return field==='advice'?coverageAdvice(row):field==='coverage'?row.coverage*100:(row as any)[field]}
function qualityRowsForOptions(excludedField: string) {
  return filterTableRows(fields.value,qualityFilters,{excludedKey:excludedField,modes:qualityFilterModes,valueResolver:qualityFilterValue})
}
const filteredCoverageFields = computed(() => filterTableRows(fields.value,qualityFilters,{modes:qualityFilterModes,valueResolver:qualityFilterValue}))

function qualityOptions(field: string) {
  return buildTableFilterOptions(qualityRowsForOptions(field),field,{valueResolver:qualityFilterValue,includeBlank:true})
}
function qualityNumericOptions(field: string, fractionDigits = 2) {
  return buildTableFilterOptions(qualityRowsForOptions(field),field,{mode:'number',valueResolver:qualityFilterValue,label:value=>Number(value).toLocaleString('zh-CN',{minimumFractionDigits:fractionDigits,maximumFractionDigits:fractionDigits})})
}

function currentScope(): StatisticsScope {
  return {
    scope_type: scopeType.value,
    scope_id: scopeType.value === 'project' ? undefined : scopeId.value || undefined,
    start_date: dateRange.value?.[0], end_date: dateRange.value?.[1], direction: direction.value || undefined,
  }
}

async function loadProjects() {
  projects.value = await fetchProjects()
  projectId.value = resolveProjectId(projects.value, route.query.project_id)
  await handleProjectChange()
}

async function handleProjectChange() {
  if (!projectId.value) return
  const requestId = ++statisticsRequestId
  ++drilldownRequestId
  drilldownVisible.value = false
  const selectedProject = projectId.value
  rememberProjectId(projectId.value)
  const results = await Promise.all([fetchTransactionAccounts(selectedProject), fetchPersonSummaries(selectedProject), fetchSavedAnalysisFilters(selectedProject)])
  if (requestId !== statisticsRequestId) return
  ;[accounts.value, people.value, savedFilters.value] = results
  scopeType.value = 'project'; scopeId.value = ''
  await loadAll()
}

function filterPayload() {
  return { scopeType: scopeType.value, scopeId: scopeId.value, dateRange: dateRange.value, direction: direction.value, activeTab: activeTab.value, fieldKey: fieldKey.value, granularity: granularity.value, includeUnknown: includeUnknown.value, includeInternal: includeInternal.value, includePlatform: includePlatform.value }
}

async function saveCurrentFilter() {
  if (!projectId.value) return
  try {
    const { value } = await ElMessageBox.prompt('为当前分析范围和筛选条件命名', '保存常用筛选', { inputPlaceholder: '例如：测试人员全部账户近三年收款', confirmButtonText: '保存', cancelButtonText: '取消' })
    await saveAnalysisFilter(projectId.value, value, filterPayload())
    savedFilters.value = await fetchSavedAnalysisFilters(projectId.value)
    ElMessage.success('筛选方案已保存')
  } catch (error) { if (error !== 'cancel' && error !== 'close') showError(error, '保存筛选失败') }
}

async function applySavedFilter(value: string) {
  const saved = savedFilters.value.find(item => item.id === value)?.filter
  if (!saved) return
  scopeType.value = saved.scopeType || 'project'; scopeId.value = saved.scopeId || ''
  dateRange.value = saved.dateRange || []; direction.value = saved.direction || ''; activeTab.value = saved.activeTab || 'field'
  fieldKey.value = saved.fieldKey || 'counterparty_name'; granularity.value = saved.granularity || 'month'
  includeUnknown.value = !!saved.includeUnknown; includeInternal.value = !!saved.includeInternal; includePlatform.value = !!saved.includePlatform
  await loadAll()
}

async function removeSavedFilter() {
  if (!savedFilterId.value) return
  try {
    await ElMessageBox.confirm('确认删除当前常用筛选？', '删除筛选', { type: 'warning' })
    await deleteAnalysisFilter(projectId.value, savedFilterId.value); savedFilterId.value = ''; savedFilters.value = await fetchSavedAnalysisFilters(projectId.value)
    ElMessage.success('筛选方案已删除')
  } catch (error) { if (error !== 'cancel' && error !== 'close') showError(error, '删除筛选失败') }
}

async function saveCurrentSnapshot() {
  if (!projectId.value) return
  try {
    const { value } = await ElMessageBox.prompt('快照会固化当前统计结果，便于后续对比和写报告', '保存分析快照', { inputPlaceholder: '输入快照名称', confirmButtonText: '保存', cancelButtonText: '取消' })
    const result = activeTab.value === 'time' ? { items: timeItems.value, summary: timeSummary.value, granularity: granularity.value } : activeTab.value === 'quality' ? { fields: fields.value, transaction_count: transactionCount.value } : { items: fieldItems.value, summary: fieldSummary.value, field_key: fieldKey.value }
    await saveAnalysisSnapshot(projectId.value, { name: value, snapshot_type: activeTab.value, scope: { ...currentScope(), filters: filterPayload() }, result })
    ElMessage.success('分析快照已保存')
  } catch (error) { if (error !== 'cancel' && error !== 'close') showError(error, '保存快照失败') }
}

async function exportCurrent() {
  if (!projectId.value || activeTab.value === 'quality') { ElMessage.info('数据完整率请通过综合报告导出'); return }
  exporting.value = true
  try {
    const { blob, filename } = await downloadStatistics(projectId.value, { mode: activeTab.value, ...currentScope(), field_key: fieldKey.value, granularity: granularity.value, include_unknown: includeUnknown.value, include_internal: includeInternal.value, include_platform: includePlatform.value })
    const url = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = url; link.download = filename || '统计分析.xlsx'; link.click(); URL.revokeObjectURL(url)
    ElMessage.success('统计结果已导出')
  } catch (error) { showError(error, '导出统计失败') } finally { exporting.value = false }
}

async function handleScopeTypeChange() {
  scopeId.value = scopeType.value === 'account' ? accounts.value[0]?.account_number || '' : scopeType.value === 'person' ? people.value[0]?.person_id || '' : ''
  await loadAll()
}

async function loadAll() {
  if (!projectId.value || (scopeType.value !== 'project' && !scopeId.value)) return
  const requestId = ++statisticsRequestId
  loading.value = true
  try {
    const catalog = await fetchStatisticsCatalog(projectId.value, currentScope())
    if (requestId !== statisticsRequestId) return
    fields.value = catalog.fields; transactionCount.value = catalog.transaction_count; catalogNotice.value = catalog.notice
    if (!selectedField.value?.available) fieldKey.value = availableFields.value[0]?.key || ''
    if (activeTab.value === 'time') await loadTimeStatistics(false, requestId)
    else if (activeTab.value === 'field' && fieldKey.value) await loadFieldStatistics(false, requestId)
  } catch (error) { if (requestId === statisticsRequestId) showError(error, '加载统计分析失败') }
  finally { if (requestId === statisticsRequestId) loading.value = false }
}

async function loadFieldStatistics(showLoading = true, requestId = ++statisticsRequestId) {
  if (!projectId.value || !fieldKey.value) return
  if (showLoading) loading.value = true
  try {
    const data = await fetchFieldStatistics(projectId.value, fieldKey.value, currentScope(), includeUnknown.value, includeInternal.value, includePlatform.value)
    if (requestId !== statisticsRequestId) return
    fieldItems.value = data.items; fieldSummary.value = data.summary; fieldNotice.value = data.notice || ''
  } catch (error) { if (requestId === statisticsRequestId) showError(error, '加载字段统计失败') }
  finally { if (requestId === statisticsRequestId) loading.value = false }
}

async function loadTimeStatistics(showLoading = true, requestId = ++statisticsRequestId) {
  if (!projectId.value) return
  if (showLoading) loading.value = true
  try {
    const data = await fetchTimeStatistics(projectId.value, granularity.value, currentScope())
    if (requestId !== statisticsRequestId) return
    timeItems.value = data.items; timeSummary.value = data.summary; timeNotice.value = data.notice || ''
  } catch (error) { if (requestId === statisticsRequestId) showError(error, '加载时间统计失败') }
  finally { if (requestId === statisticsRequestId) loading.value = false }
}

function handleTabChange(name: string | number) { if (name === 'time') loadTimeStatistics(); else if (name === 'field') loadFieldStatistics() }

async function openFieldDrilldown(row: StatisticsRow) { await openDrilldown(row, { field_key: fieldKey.value, value: row.value }, `${selectedField.value?.label || '字段'}：${row.value}`) }
async function openTimeDrilldown(row: StatisticsRow) { await openDrilldown(row, { granularity: granularity.value, value: row.value }, `时间范围：${row.value}`) }
async function openDrilldown(row: StatisticsRow, filter: Record<string, string>, title: string) {
  ++drilldownRequestId
  drilldownLoading.value = false
  drilldownLoadingAll.value = false
  Object.assign(drilldownFilters,{transaction_date:[],transaction_time:[],account_name:[],account_number:[],income_amount:{},expense_amount:{},balance:{},counterparty_name:[],counterparty_account:[],transaction_summary:[],source:[]})
  drilldownSort.value={prop:'',order:null}
  drilldownVisible.value = true; drilldownItems.value=[];drilldownTotal.value=Number(row.transaction_count||0); drilldownTitle.value = `${title} · ${row.transaction_count}笔`;drilldownQuery.value={...currentScope(),...filter,include_unknown:includeUnknown.value,include_internal:includeInternal.value,include_platform:includePlatform.value}
  await loadMoreDrilldown()
}

async function loadMoreDrilldown() {
  if(drilldownLoading.value||!drilldownVisible.value||drilldownItems.value.length>=drilldownTotal.value)return
  const requestId=drilldownRequestId
  drilldownLoading.value=true
  try {
    const result=await fetchStatisticsDrilldown(projectId.value,{...drilldownQuery.value,limit:500,offset:drilldownItems.value.length})
    if(requestId!==drilldownRequestId||!drilldownVisible.value)return
    drilldownItems.value.push(...result.items);drilldownTotal.value=result.total
  } catch (error) { if (requestId === drilldownRequestId) showError(error, '加载对应流水失败') }
  finally { if (requestId === drilldownRequestId) drilldownLoading.value = false }
}

async function loadAllDrilldown(){
  if(drilldownLoadingAll.value||drilldownItems.value.length>=drilldownTotal.value)return
  drilldownLoadingAll.value=true
  const requestId=drilldownRequestId
  try{
    while(requestId===drilldownRequestId&&drilldownVisible.value&&drilldownItems.value.length<drilldownTotal.value){
      const before=drilldownItems.value.length
      await loadMoreDrilldown()
      if(drilldownItems.value.length===before)break
      await nextTick()
    }
  }finally{if(requestId===drilldownRequestId)drilldownLoadingAll.value=false}
}

function coverageText(value: number) { return `${Math.round(value * 100)}%` }
function coverageStatus(value: number) { return value >= .95 ? 'success' : value < .5 ? 'exception' : undefined }
function coverageLevel(value: number) { return value >= .95 ? '完整' : value >= .8 ? '较完整' : value > 0 ? '缺失较多' : '无数据' }
function coverageAdvice(row: AnalysisFieldCoverage) { return !row.available ? '自动隐藏，不进入分析结论' : row.coverage < .5 ? '仅作辅助参考，并提示数据缺口' : row.coverage < .8 ? '统计时标明缺失数量' : '可以进入常规统计' }
function coverageAdviceSort(row: AnalysisFieldCoverage) { return coverageAdvice(row) }
function shortId(value?: string) { return value ? value.slice(0, 8) : '-' }
function showError(error: unknown, fallback: string) { ElMessage.error(apiErrorText(error,fallback)) }

const StatisticsContent = defineComponent({
  props: { items: { type: Array as () => StatisticsRow[], default: () => [] }, summary: { type: Object, default: () => ({}) }, loading: Boolean, chartMode: { type: String, default: 'field' } },
  emits: ['row-click'],
  setup(props, { emit }) {
    const filters = reactive<Record<string, any>>({ value: [], transaction_count: {}, income_amount: {}, expense_amount: {}, net_amount: {}, max_amount: {}, first_date: [], last_date: [] })
    const activeFilterCount = computed(() => Object.values(filters).filter(hasTableFilterValue).length)
    const clearFilters = () => { for (const key of Object.keys(filters)) filters[key] = ['transaction_count', 'income_amount', 'expense_amount', 'net_amount', 'max_amount'].includes(key) ? {} : [] }
    const filterModes={transaction_count:'number',income_amount:'number',expense_amount:'number',net_amount:'number',max_amount:'number',first_date:'date',last_date:'date'} as const
    const filteredItems = computed(() => filterTableRows(props.items as StatisticsRow[],filters,{modes:filterModes}))
    const rowsForOptions = (excludedField: string) => filterTableRows(props.items as StatisticsRow[],filters,{excludedKey:excludedField,modes:filterModes})
    const filteredSummary = computed(() => filteredItems.value.reduce((summary, item) => {
      summary.transaction_count += Number(item.transaction_count || 0)
      summary.income_amount += Number(item.income_amount || 0)
      summary.expense_amount += Number(item.expense_amount || 0)
      return summary
    }, { transaction_count: 0, income_amount: 0, expense_amount: 0 }))
    const selectOptions = (field: string) => {
      return buildTableFilterOptions(rowsForOptions(field),field,{includeBlank:true})
    }
    const numericOptions = (field: string, fractionDigits = field === 'transaction_count' ? 0 : 2) => {
      return buildTableFilterOptions(rowsForOptions(field),field,{mode:'number',label:value=>Number(value).toLocaleString('zh-CN',{minimumFractionDigits:fractionDigits,maximumFractionDigits:fractionDigits})})
    }
    const chartElement = ref<HTMLDivElement>()
    const chartLimit = ref<'20' | '50' | '100' | 'all'>('20')
    const chartLimitOptions = [
      { label: '前20项', value: '20' },
      { label: '前50项', value: '50' },
      { label: '前100项', value: '100' },
      { label: '全部', value: 'all' },
    ]
    const chartItems = computed(() => {
      if (props.chartMode !== 'field' || chartLimit.value === 'all') return filteredItems.value
      return filteredItems.value.slice(0, Number(chartLimit.value))
    })
    const compact = useCompactViewport()
    const chartHeight = computed(() => props.chartMode === 'field'
      ? Math.max(compact.value ? 240 : 270, chartItems.value.length * 29 + 70)
      : compact.value ? 280 : 320)
    let chart: ECharts | undefined
    let observer: ResizeObserver | undefined
    const draw = async () => {
      await nextTick(); if (!chartElement.value) return
      chart ||= initChart(chartElement.value)
      const source = props.chartMode === 'field' ? [...chartItems.value].reverse() : chartItems.value
      const fieldLabelWidth = compact.value ? 84 : 164
      const chartTheme = getComputedStyle(chartElement.value)
      const color = (token: string) => chartTheme.getPropertyValue(`--app-${token}`).trim()
      const secondaryText = color('muted')
      const gridLine = { lineStyle: { color: color('border'), type: 'dashed' as const } }
      const axis = { axisLabel: { color: secondaryText }, axisLine: { lineStyle: { color: color('border') } } }
      chart.setOption({
        animationDuration: 180, color: [color('chart-income'), color('chart-expense')], textStyle: { color: secondaryText, fontFamily: chartTheme.fontFamily },
        tooltip: { trigger: 'axis', backgroundColor: color('overlay'), borderColor: color('border'), textStyle: { color: color('text') }, axisPointer: { lineStyle: { color: secondaryText } }, valueFormatter: (value: number) => `${Number(value).toLocaleString('zh-CN')} 元` },
        legend: { top: 6, right: 12, icon: 'roundRect', itemWidth: 12, textStyle: { color: secondaryText }, data: ['收入', '支出'] },
        grid: props.chartMode === 'field' ? { left: fieldLabelWidth + 18, right: 18, top: 42, bottom: 28 } : { left: 66, right: 18, top: 42, bottom: 65 },
        xAxis: props.chartMode === 'field' ? { ...axis, type: 'value', axisLabel: { ...axis.axisLabel, hideOverlap: true }, splitLine: gridLine } : { ...axis, type: 'category', data: source.map(item => item.value), axisLabel: { ...axis.axisLabel, hideOverlap: true, rotate: source.length > (compact.value ? 5 : 12) ? 35 : 0 } },
        yAxis: props.chartMode === 'field' ? { ...axis, type: 'category', data: source.map(item => item.value), axisLabel: { ...axis.axisLabel, width: fieldLabelWidth, overflow: 'truncate' } } : { ...axis, type: 'value', splitLine: gridLine },
        series: [
          { name: '收入', type: 'bar', data: source.map(item => Number(item.income_amount)), barMaxWidth: 22 },
          { name: '支出', type: 'bar', data: source.map(item => Number(item.expense_amount)), barMaxWidth: 22 },
        ],
      }, true)
      chart.resize()
    }
    onMounted(() => { draw(); if (chartElement.value) { observer = new ResizeObserver(() => chart?.resize()); observer.observe(chartElement.value) } })
    watch(() => [props.items, props.chartMode, filters, chartLimit.value, compact.value], draw, { deep: true })
    onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
    const filterColumn = (label: string, prop: string, mode: 'select' | 'number' | 'date', extra: Record<string, unknown> = {}, render?: (row: any) => any) =>
      h(resolveComponent('el-table-column'), {
        prop, sortable: true, sortMethod: mode === 'number' ? (a: any, b: any) => Number(a[prop] || 0) - Number(b[prop] || 0) : undefined, ...extra,
      }, {
        header: () => h(TableColumnFilter, {
          label, mode,
          loadOptions: () => mode === 'select' ? selectOptions(prop) : mode === 'number' ? numericOptions(prop) : [],
          modelValue: filters[prop],
          'onUpdate:modelValue': (value: any) => { filters[prop] = value },
        }),
        default: render ? ({ row }: { row: any }) => render(row) : undefined,
      })
    return () => h('div', { class: 'statistics-content' }, [
      activeFilterCount.value ? h('div', { class: 'filter-state-bar' }, [
        h('span', `当前已筛选 ${activeFilterCount.value} 列，显示 ${filteredItems.value.length} / ${props.items.length} 项`),
        h(resolveComponent('el-button'), { link: true, type: 'primary', onClick: clearFilters }, () => '清除全部筛选'),
      ]) : null,
      h('div', { class: 'summary-strip' }, [
        metric('交易笔数', filteredSummary.value.transaction_count.toLocaleString('zh-CN')),
        metric('收入合计', money(String(filteredSummary.value.income_amount)), 'income'),
        metric('支出合计', money(String(filteredSummary.value.expense_amount)), 'expense'),
        metric('净流量', money(String(filteredSummary.value.income_amount - filteredSummary.value.expense_amount))),
      ]),
      h('div', { class: 'statistics-grid' }, [
        h('section', { class: 'chart-pane' }, [
          h('div', { class: 'pane-heading' }, [
            h('strong', props.chartMode === 'field' ? '金额分布' : '收支变化'),
            props.chartMode === 'field'
              ? h('div', { class: 'chart-range-control' }, [
                  h('span', `当前显示 ${chartItems.value.length} / ${filteredItems.value.length} 项`),
                  h(resolveComponent('el-select'), {
                    modelValue: chartLimit.value,
                    size: 'small',
                    'aria-label': '图表显示数量',
                    'onUpdate:modelValue': (value: '20' | '50' | '100' | 'all') => { chartLimit.value = value },
                  }, () => chartLimitOptions.map(option => h(resolveComponent('el-option'), option))),
                ])
              : h('span', `${filteredItems.value.length}个时间段`),
          ]),
          h('div', { class: 'statistics-chart-scroll' }, [
            h('div', { ref: chartElement, class: 'statistics-chart', style: { height: `${chartHeight.value}px` } }),
          ]),
        ]),
        h('section', { class: 'table-pane' }, [
          h('div', { class: 'pane-heading' }, [h('strong', '统计明细'), h('span', `${filteredItems.value.length}项`)]),
          h(resolveComponent('el-table'), { data: filteredItems.value, maxHeight: 480, onRowClick: (row: StatisticsRow) => emit('row-click', row) }, () => [
            filterColumn('统计内容', 'value', 'select', { minWidth: 190, fixed: true }),
            filterColumn('笔数', 'transaction_count', 'number', { align: 'right', width: 95 }),
            filterColumn('收入', 'income_amount', 'number', { align: 'right', width: 135 }, row => h('span', { class: 'income' }, money(row.income_amount))),
            filterColumn('支出', 'expense_amount', 'number', { align: 'right', width: 135 }, row => h('span', { class: 'expense' }, money(row.expense_amount))),
            filterColumn('收支差额', 'net_amount', 'number', { align: 'right', width: 135 }, row => money(row.net_amount)),
            filterColumn('最大单笔', 'max_amount', 'number', { align: 'right', width: 135 }, row => money(row.max_amount)),
            filterColumn('首次交易', 'first_date', 'date', { width: 120 }),
            filterColumn('最后交易', 'last_date', 'date', { width: 120 }),
          ]),
        ]),
      ]),
    ])
  },
})

function metric(label: string, value: unknown, className = '') { return h('div', [h('span', label), h('strong', { class: className }, String(value))]) }

onMounted(loadProjects)
</script>

<style scoped>
.statistics-page { min-width: 0; }
.page-header { margin-bottom: 16px; }
.page-header .muted { margin: 4px 0 0; }
.header-actions .el-select { width: 180px; }
.scope-band, .analysis-toolbar, :deep(.chart-pane), :deep(.table-pane) {
  min-width: 0;
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}
.scope-band { padding: 14px 16px 0; margin-bottom: 16px; }
.scope-band .el-form { display: flex; align-items: center; flex-wrap: wrap; }
.scope-band .el-form-item { margin: 0 18px 12px 0; }
.scope-band .el-select { width: 250px; }
.scope-band .el-date-editor { width: 255px; }
.scope-status { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px 18px; min-height: 43px; padding: 10px 0; border-top: 1px solid var(--app-border); }
.scope-status > div { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
.scope-status span { color: var(--app-muted); font-size: 12px; }
.scope-status strong { font-size: 13px; overflow-wrap: anywhere; }
.scope-toggle { min-height: 40px; margin-bottom: 10px; }
.scope-evidence { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; padding: 0 0 10px; color: var(--app-muted); font-size: 13px; }
.account-option { float: right; margin-left: 18px; color: var(--app-muted); }
.analysis-tabs :deep(.el-tabs__header) { margin-bottom: 14px; }
.analysis-tabs :deep(.el-tabs__item) { height: 41px; font-weight: 600; }
.analysis-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 16px; padding: 10px 12px; margin-bottom: 12px; }
.dimension-select { display: flex; align-items: center; gap: 9px; }
.dimension-select > span { color: var(--app-muted); font-size: 12px; white-space: nowrap; }
.dimension-select .el-select { width: min(260px, 100%); }
.toolbar-options { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; }
.toolbar-options .el-checkbox { margin-right: 0; }
.field-description { margin-left: auto; color: var(--app-muted); font-size: 12px; max-width: 340px; line-height: 1.45; }
.quality-summary, :deep(.summary-strip) { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 12px 0 16px; }
.quality-summary > div, :deep(.summary-strip > div) {
  min-width: 0;
  padding: 15px 16px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}
.quality-summary span, :deep(.summary-strip span) { display: block; color: var(--app-muted); font-size: 12px; margin-bottom: 7px; }
.quality-summary strong, :deep(.summary-strip strong) { font-size: clamp(18px, 2.1vw, 28px); font-weight: 650; line-height: 1.15; font-variant-numeric: tabular-nums; letter-spacing: -.035em; overflow-wrap: anywhere; }
.filter-state-bar, .drawer-summary { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px 12px; padding: 9px 12px; margin: 10px 0; border-radius: 7px; background: var(--app-accent-soft); color: light-dark(#255457, var(--app-accent)); font-size: 13px; }
:deep(.statistics-grid) { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
:deep(.table-pane) { overflow: hidden; }
:deep(.pane-heading) { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; min-height: 49px; padding: 10px 15px; border-bottom: 1px solid var(--app-border); }
:deep(.pane-heading strong) { font-size: 15px; }
:deep(.pane-heading span) { color: var(--app-muted); font-size: 12px; }
:deep(.chart-range-control) { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
:deep(.chart-range-control .el-select) { width: 96px; }
:deep(.statistics-chart-scroll) { max-height: 416px; overflow: auto; scrollbar-gutter: stable; }
:deep(.table-pane .el-table__inner-wrapper::before) { display: none; }
:deep(.statistics-content .el-table__row) { cursor: pointer; }
.coverage-cell { display: grid; grid-template-columns: minmax(100px, 1fr) 65px; align-items: center; gap: 10px; }
.warning-text, :deep(.expense) { color: var(--app-negative); }
:deep(.income) { color: var(--app-positive); }
.drawer-summary-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
@media (max-width: 800px) {
  .header-actions .el-select { flex: 1 0 100%; width: 100%; }
  .scope-band { padding-inline: 10px; }
  .scope-band .el-form { display: block; }
  .scope-band .el-form-item { width: 100%; margin-right: 0; }
  .scope-band :deep(.el-form-item__label) { width: 68px; justify-content: flex-start; }
  .scope-band .el-select, .scope-band :deep(.date-range-field) { width: 100%; }
  .dimension-select { width: 100%; min-width: 0; align-items: flex-start; flex-direction: column; }
  .dimension-select .el-select { width: 100%; }
  .field-description { margin-left: 0; max-width: none; }
  .quality-summary, :deep(.summary-strip) { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .quality-summary > div, :deep(.summary-strip > div) { padding: 11px 12px; }
  :deep(.pane-heading) { padding-inline: 11px; }
}
</style>

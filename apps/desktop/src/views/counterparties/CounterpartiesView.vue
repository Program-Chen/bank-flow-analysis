<template>
  <div class="section counterparty-page">
    <div class="header">
      <div>
        <h2>{{ pageTitle('/counterparties') }}</h2>
      </div>
      <el-button :icon="Refresh" :disabled="!requestScopeId" :loading="loading" @click="loadRankings">刷新</el-button>
    </div>

    <div class="control-band">
      <el-form inline>
        <el-form-item label="项目">
          <el-select v-model="projectId" filterable @change="loadAccounts">
            <el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="分析范围">
          <el-segmented v-model="scopeType" :options="scopeOptions" @change="handleScopeChange" />
        </el-form-item>
        <el-form-item v-if="scopeType === 'person'" label="人员">
          <el-select v-model="personId" filterable placeholder="选择人员" @change="handlePersonChange">
            <el-option v-for="person in people" :key="person.person_id" :label="`${person.person_name}（${person.account_count}个账户）`" :value="person.person_id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="scopeType === 'person'" label="账户范围">
          <el-segmented v-model="personAccountMode" :options="accountRangeOptions" @change="handlePersonAccountModeChange" />
        </el-form-item>
        <el-form-item v-if="scopeType === 'person' && personAccountMode === 'account'" label="人员账户">
          <el-select v-model="personAccountNumber" class="subject-account-select" filterable placeholder="选择该人员的一个账户" @change="loadRankings">
            <el-option
              v-for="account in personAccounts"
              :key="account.account_number"
              :label="`${account.bank_name || '银行待识别'} · ${account.account_number} · ${account.account_type_label || '类型待确认'}（${account.transaction_count}笔）`"
              :value="account.account_number"
            />
          </el-select>
          <span v-if="!personAccounts.length" class="scope-warning">该人员暂无已归属账户，请先核对账户归属</span>
        </el-form-item>
        <el-form-item v-else-if="scopeType === 'organization'" label="单位机构">
          <el-select v-model="organizationId" class="organization-select" filterable placeholder="选择单位机构" @change="handleOrganizationChange">
            <el-option
              v-for="organization in organizations"
              :key="organization.organization_id"
              :label="`${organization.organization_name} · ${organizationTypeLabel(organization.organization_type)}（${organization.account_count}个账户，${Number(organization.transaction_count || 0).toLocaleString('zh-CN')}笔）`"
              :value="organization.organization_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="scopeType === 'organization'" label="账户范围">
          <el-segmented v-model="organizationAccountMode" :options="accountRangeOptions" @change="handleOrganizationAccountModeChange" />
        </el-form-item>
        <el-form-item v-if="scopeType === 'organization' && organizationAccountMode === 'account'" label="机构账户">
          <el-select v-model="organizationAccountNumber" class="subject-account-select" filterable placeholder="选择该机构的一个账户" @change="loadRankings">
            <el-option
              v-for="account in organizationAccounts"
              :key="account.account_number"
              :label="`${account.bank_name || '银行待识别'} · ${account.account_number} · ${account.account_type_label || '类型待确认'}（${account.transaction_count}笔）`"
              :value="account.account_number"
            />
          </el-select>
          <span v-if="!organizationAccounts.length" class="scope-warning">该机构暂无已归属账户，请先核对账户归属</span>
        </el-form-item>
        <el-form-item v-else label="本方账户">
          <el-select v-model="scopeId" filterable placeholder="选择要分析的账户" @change="loadRankings">
            <el-option v-for="account in accounts" :key="account.account_number" :label="`${account.account_name || '未识别户名'} · ${account.account_number} · ${account.account_type_label || '类型待确认'}（${account.transaction_count}笔）`" :value="account.account_number" />
          </el-select>
        </el-form-item>
        <el-form-item label="查找对象">
          <el-input v-model="keyword" :prefix-icon="Search" clearable placeholder="姓名、公司、账号或银行" />
        </el-form-item>
      </el-form>
      <div class="filter-line">
        <el-segmented v-model="direction" :options="directionOptions" />
        <el-segmented v-model="sortMode" :options="sortOptions" />
        <el-checkbox v-model="includeInternal" @change="loadRankings">显示项目内账户</el-checkbox>
        <el-checkbox v-model="includeUnknown" @change="loadRankings">显示未识别记录</el-checkbox>
        <el-checkbox v-model="includePlatform" @change="loadRankings">显示支付/现金渠道</el-checkbox>
        <el-button v-if="activeColumnFilterCount" link type="primary" @click="clearColumnFilters">清除 {{ activeColumnFilterCount }} 列筛选</el-button>
      </div>
    </div>

    <div class="quality-notice" v-if="unknownSummary.count" :class="{ expanded: includeUnknown }">
      <el-icon><InfoFilled /></el-icon>
      <span>另有 {{ unknownSummary.count.toLocaleString('zh-CN') }} 笔记录缺少有效交易对手，合计 {{ money(unknownSummary.amount) }}。{{ includeUnknown ? '当前已显示在下方清单中。' : '当前已从对象排名中排除。' }}</span>
      <el-tag v-if="includeUnknown" size="small" type="warning">已显示</el-tag>
      <el-button link type="primary" :loading="loading" @click="toggleUnknown">{{ includeUnknown ? '收起未识别记录' : '查看未识别记录' }}</el-button>
    </div>
    <div class="quality-notice channel-notice" v-if="platformSummary.count" :class="{ expanded: includePlatform }">
      <el-icon><InfoFilled /></el-icon>
      <span>{{ platformSummary.count.toLocaleString('zh-CN') }} 笔交易仅识别到支付或现金渠道，不能据此认定实际交易对象。{{ includePlatform ? '当前已显示在下方清单中。' : '当前已从对象排名中排除。' }}</span>
      <el-tag v-if="includePlatform" size="small" type="primary">已显示</el-tag>
      <el-button link type="primary" :loading="loading" @click="togglePlatform">{{ includePlatform ? '收起渠道记录' : '查看渠道记录' }}</el-button>
    </div>

    <div class="metrics">
      <div><span>筛选后交易对象</span><strong>{{ filteredRankings.length.toLocaleString('zh-CN') }}</strong></div>
      <div><span>往来笔数</span><strong>{{ summary.count.toLocaleString('zh-CN') }}</strong></div>
      <div><span>从对方转入</span><strong class="income">{{ money(summary.income) }}</strong></div>
      <div><span>向对方转出</span><strong class="expense">{{ money(summary.expense) }}</strong></div>
    </div>

    <el-table
      :data="pagedRankings"
      stripe
      border
      height="calc(100vh - 440px)"
      v-loading="loading"
      :empty-text="counterpartyEmptyText"
      @row-click="openDetail"
    >
      <el-table-column type="index" :index="rowIndex" label="#" width="58" />
      <el-table-column prop="counterparty_name" min-width="220" fixed sortable>
        <template #header><TableColumnFilter label="交易对象" mode="select" :load-options="() => columnOptions('counterparty_name')" v-model="columnFilters.counterparty_name" /></template>
        <template #default="{ row }">
          <div class="name-cell">
            <strong>{{ row.counterparty_name }}</strong>
            <div>
              <el-tag size="small" :type="objectTag(row.object_type)" effect="plain">{{ objectLabel(row.object_type) }}</el-tag>
              <span v-if="row.name_source === 'summary'" class="source-note">从摘要识别</span>
            </div>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="counterparty_account" min-width="190" sortable>
        <template #header><TableColumnFilter label="对方账号" mode="select" :load-options="() => columnOptions('counterparty_account')" v-model="columnFilters.counterparty_account" /></template>
        <template #default="{ row }"><span>{{ row.counterparty_accounts.length > 1 ? `${row.counterparty_accounts.length}个账号` : row.counterparty_account || '-' }}</span><small v-if="row.counterparty_accounts.length > 1" class="merged-note">点击查看</small></template>
      </el-table-column>
      <el-table-column prop="counterparty_bank" min-width="180" show-overflow-tooltip sortable><template #header><TableColumnFilter label="对方开户行" mode="select" :load-options="() => columnOptions('counterparty_bank')" v-model="columnFilters.counterparty_bank" /></template><template #default="{ row }">{{ row.counterparty_bank || '-' }}</template></el-table-column>
      <el-table-column prop="transaction_count" width="95" sortable><template #header><TableColumnFilter label="笔数" mode="number" :load-options="() => numericColumnOptions('transaction_count', 0)" v-model="columnFilters.transaction_count" /></template></el-table-column>
      <el-table-column prop="income_amount" width="145" sortable :sort-method="sortIncome"><template #header><TableColumnFilter label="从对方转入" mode="number" :load-options="() => numericColumnOptions('income_amount')" v-model="columnFilters.income_amount" /></template><template #default="{ row }"><span class="money income">{{ money(row.income_amount) }}</span></template></el-table-column>
      <el-table-column prop="expense_amount" width="145" sortable :sort-method="sortExpense"><template #header><TableColumnFilter label="向对方转出" mode="number" :load-options="() => numericColumnOptions('expense_amount')" v-model="columnFilters.expense_amount" /></template><template #default="{ row }"><span class="money expense">{{ money(row.expense_amount) }}</span></template></el-table-column>
      <el-table-column prop="total_amount" width="145" sortable :sort-method="sortTotal"><template #header><TableColumnFilter label="往来合计" mode="number" :load-options="() => numericColumnOptions('total_amount')" v-model="columnFilters.total_amount" /></template><template #default="{ row }"><strong class="money">{{ money(row.total_amount) }}</strong></template></el-table-column>
      <el-table-column prop="direction" width="115" sortable><template #header><TableColumnFilter label="往来方向" mode="select" :load-options="() => columnOptions('direction')" v-model="columnFilters.direction" /></template><template #default="{ row }"><el-tag size="small" :type="directionTag(row.direction)">{{ directionLabel(row.direction) }}</el-tag></template></el-table-column>
      <el-table-column prop="first_transaction_date" width="125" sortable><template #header><TableColumnFilter label="首次交易" mode="date" v-model="columnFilters.first_transaction_date" /></template></el-table-column>
      <el-table-column prop="last_transaction_date" width="125" sortable><template #header><TableColumnFilter label="最后交易" mode="date" v-model="columnFilters.last_transaction_date" /></template></el-table-column>
      <el-table-column prop="max_transaction_amount" width="135" sortable :sort-method="sortMax"><template #header><TableColumnFilter label="最大单笔" mode="number" :load-options="() => numericColumnOptions('max_transaction_amount')" v-model="columnFilters.max_transaction_amount" /></template><template #default="{ row }">{{ money(row.max_transaction_amount) }}</template></el-table-column>
      <el-table-column prop="common_summary" min-width="260" sortable>
        <template #header><TableColumnFilter label="常见摘要" mode="select" :load-options="() => columnOptions('common_summary')" v-model="columnFilters.common_summary" /></template>
        <template #default="{ row }">
          <div class="summary-list">
            <span v-for="item in row.common_summaries" :key="item.text" :title="item.text">{{ item.text }}<small>×{{ item.count }}</small></span>
            <span v-if="!row.common_summaries.length">-</span>
          </div>
        </template>
      </el-table-column>
    </el-table>
    <div class="pagination-bar">
      <span>共 {{ sortedRankings.length.toLocaleString('zh-CN') }} 个对象</span>
      <el-pagination v-model:current-page="currentPage" :page-size="pageSize" :total="sortedRankings.length" layout="prev, pager, next, jumper" background />
    </div>

    <el-drawer v-model="detailVisible" title="交易对象往来详情" size="78%" class="app-detail-drawer" destroy-on-close>
      <div class="drawer-scroll-body">
      <template v-if="selected">
        <div class="detail-title"><h3>{{ selected.counterparty_name }}</h3><el-tag :type="objectTag(selected.object_type)">{{ objectLabel(selected.object_type) }}</el-tag></div>
        <el-descriptions :column="1" border>
          <el-descriptions-item label="合并说明">{{ selected.merge_basis }}（可信度 {{ Math.round(selected.merge_confidence * 100) }}%）</el-descriptions-item>
          <el-descriptions-item label="涉及本方账户">{{ selected.source_accounts.length }} 个</el-descriptions-item>
          <el-descriptions-item label="开户银行">{{ selected.counterparty_bank || '未提供' }}</el-descriptions-item>
          <el-descriptions-item label="往来期间">{{ selected.first_transaction_date || '-' }} 至 {{ selected.last_transaction_date || '-' }}</el-descriptions-item>
          <el-descriptions-item label="交易笔数">{{ selected.transaction_count }}</el-descriptions-item>
          <el-descriptions-item label="从对方转入">{{ money(selected.income_amount) }}</el-descriptions-item>
          <el-descriptions-item label="向对方转出">{{ money(selected.expense_amount) }}</el-descriptions-item>
          <el-descriptions-item label="收支差额">{{ signedMoney(selected.net_amount) }}</el-descriptions-item>
          <el-descriptions-item label="最大单笔">{{ money(selected.max_transaction_amount) }}</el-descriptions-item>
        </el-descriptions>
        <h4>该对象使用的账号</h4>
        <el-table :data="selected.counterparty_accounts" border size="small" max-height="230">
          <el-table-column prop="account" label="对方账号" min-width="190" sortable />
          <el-table-column prop="bank" label="开户行" min-width="180" sortable />
          <el-table-column prop="count" label="笔数" width="90" sortable />
          <el-table-column prop="income" label="转入" width="140" sortable><template #default="{ row }">{{ money(row.income) }}</template></el-table-column>
          <el-table-column prop="expense" label="转出" width="140" sortable><template #default="{ row }">{{ money(row.expense) }}</template></el-table-column>
        </el-table>
        <h4>常见交易说明</h4>
        <div class="detail-summaries"><div v-for="item in selected.common_summaries" :key="item.text"><span>{{ item.text }}</span><b>{{ item.count }} 笔</b></div><el-empty v-if="!selected.common_summaries.length" description="没有交易说明" :image-size="60" /></div>
        <el-alert v-if="selected.object_type === 'platform' || selected.object_type === 'channel'" title="这是支付、清算或现金渠道，不等同于实际付款人或收款人。需要结合平台明细或现金凭证继续核实。" type="warning" :closable="false" show-icon />
        <el-alert v-if="selected.object_type === 'unknown'" title="该组记录缺少有效姓名和账号，不能当作一个真实交易对象。" type="warning" :closable="false" show-icon />
        <h4>发生交易的简要内容</h4>
        <div class="detail-count">共 {{ detailTotal.toLocaleString('zh-CN') }} 笔，显示最近 {{ detailTransactions.length.toLocaleString('zh-CN') }} 笔；点击统计对象后自动读取。</div>
        <el-table :data="detailTransactions" border stripe height="360" v-loading="detailLoading" @row-click="openEvidence">
          <el-table-column prop="transaction_date" label="日期" width="112" fixed sortable />
          <el-table-column prop="transaction_time" label="时间" width="95" sortable />
          <el-table-column prop="account_name" label="本方户名" min-width="135" sortable />
          <el-table-column prop="account_number" label="本方账号" min-width="180" sortable />
          <el-table-column prop="income_amount" label="收入" width="125" sortable><template #default="{ row }"><span class="income">{{ money(row.income_amount) }}</span></template></el-table-column>
          <el-table-column prop="expense_amount" label="支出" width="125" sortable><template #default="{ row }"><span class="expense">{{ money(row.expense_amount) }}</span></template></el-table-column>
          <el-table-column prop="transaction_summary" label="交易摘要" min-width="230" show-overflow-tooltip sortable />
          <el-table-column prop="source_row" label="原始定位" width="180"><template #default="{ row }">文件 {{ shortId(row.source_file_id) }} · 页 {{ row.source_page || '-' }} · 行 {{ row.source_row || '-' }}</template></el-table-column>
        </el-table>
      </template>
      </div>
    </el-drawer>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="projectId" :transaction="evidenceTransaction"/>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Info as InfoFilled, RefreshCw as Refresh, Search } from '@lucide/vue'
import TableColumnFilter from '../../components/TableColumnFilter.vue'
import { buildTableFilterOptions, filterTableRows, hasTableFilterValue } from '../../utils/tableFilters'
import { fetchCounterpartyRankings, fetchCounterpartyTransactions, fetchOrganizationSummaries, fetchPersonSummaries, fetchProjects, fetchTransactionAccounts } from '../../api/projects'
import type { CounterpartyRanking, Project, TransactionAccount, TransactionPreview } from '../../types/project'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { apiErrorText, formatMoney as money } from '../../utils/display'

const route = useRoute()

const projects = ref<Project[]>([])
const accounts = ref<TransactionAccount[]>([])
const people = ref<any[]>([])
const organizations = ref<any[]>([])
const projectId = ref('')
const scopeType = ref<'person' | 'organization' | 'account'>('person')
const scopeId = ref('')
const personId = ref('')
const personAccountMode = ref<'all' | 'account'>('all')
const personAccountNumber = ref('')
const organizationId = ref('')
const organizationAccountMode = ref<'all' | 'account'>('all')
const organizationAccountNumber = ref('')
const loading = ref(false)
const rankings = ref<CounterpartyRanking[]>([])
const unknownRows = ref<CounterpartyRanking[]>([])
const platformRows = ref<CounterpartyRanking[]>([])
const keyword = ref('')
const direction = ref<'all' | 'income' | 'expense' | 'both'>('all')
const sortMode = ref<'amount' | 'count' | 'recent'>('amount')
const includeUnknown = ref(false)
const includeInternal = ref(false)
const includePlatform = ref(false)
const selected = ref<CounterpartyRanking | null>(null)
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailTransactions = ref<TransactionPreview[]>([])
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
function openEvidence(row:TransactionPreview){evidenceTransaction.value=row;evidenceVisible.value=true}
const detailTotal = ref(0)
const currentPage = ref(1)
const pageSize = 100
const columnFilters = ref<Record<string, any>>({
  counterparty_name: [], counterparty_account: [], counterparty_bank: [], transaction_count: {},
  income_amount: {}, expense_amount: {}, total_amount: {}, direction: [], first_transaction_date: [],
  last_transaction_date: [], max_transaction_amount: {}, common_summary: [],
})
const activeColumnFilterCount=computed(()=>Object.values(columnFilters.value).filter(hasTableFilterValue).length)
const counterpartyEmptyText=computed(()=>!requestScopeId.value?'请先选择人员、单位机构或银行账户':keyword.value.trim()||direction.value!=='all'||activeColumnFilterCount.value?'没有符合当前筛选条件的交易对象，请调整或清除条件':'当前分析范围没有可识别的交易对象')
function clearColumnFilters(){for(const key of Object.keys(columnFilters.value))columnFilters.value[key]=['transaction_count','income_amount','expense_amount','total_amount','max_transaction_amount'].includes(key)?{}:[];currentPage.value=1}

const scopeOptions = [
  { label: '人员账户', value: 'person' },
  { label: '单位机构账户', value: 'organization' },
  { label: '项目任一账户', value: 'account' },
]
const accountRangeOptions = [
  { label: '全部账户', value: 'all' },
  { label: '指定账户', value: 'account' },
]
const directionOptions = [{ label: '全部方向', value: 'all' }, { label: '对方转入', value: 'income' }, { label: '向对方转出', value: 'expense' }, { label: '双向往来', value: 'both' }]
const sortOptions = [{ label: '按金额', value: 'amount' }, { label: '按笔数', value: 'count' }, { label: '按最近交易', value: 'recent' }]

const personAccounts = computed(() => accounts.value.filter(account =>
  account.owner_entity_type === 'person' && account.owner_entity_id === personId.value
))
const organizationAccounts = computed(() => accounts.value.filter(account =>
  account.owner_entity_type === 'company' && account.owner_entity_id === organizationId.value
))
const requestScopeType = computed<'person' | 'organization' | 'account'>(() => {
  if (scopeType.value === 'person' && personAccountMode.value === 'account') return 'account'
  if (scopeType.value === 'organization' && organizationAccountMode.value === 'account') return 'account'
  return scopeType.value
})
const requestScopeId = computed(() => {
  if (scopeType.value === 'person') return personAccountMode.value === 'account' ? personAccountNumber.value : personId.value
  if (scopeType.value !== 'organization') return scopeId.value
  return organizationAccountMode.value === 'account' ? organizationAccountNumber.value : organizationId.value
})

function matchesRankingScope(item: CounterpartyRanking) {
  if (!includePlatform.value && ['platform', 'channel'].includes(item.object_type)) return false
  if (direction.value !== 'all' && item.direction !== direction.value && item.direction !== 'both') return false
  const query = keyword.value.trim().toLowerCase()
  if (query && ![item.counterparty_name, item.counterparty_account, item.counterparty_bank, item.common_summary, ...item.counterparty_accounts.map(value => value.account)].some(value => String(value || '').toLowerCase().includes(query))) return false
  return true
}
function rankingRowsForOptions(excludedField: string) {
  return filterTableRows(rankings.value.filter(matchesRankingScope), columnFilters.value, {
    excludedKey: excludedField,
    modes: rankingFilterModes,
    valueResolver: rankingFilterValue,
  })
}
const rankingFilterModes={first_transaction_date:'date',last_transaction_date:'date'} as const
function rankingFilterValue(item:CounterpartyRanking,field:string){
  return field==='counterparty_account'&&item.counterparty_accounts.length?item.counterparty_accounts.map(entry=>entry.account):(item as any)[field]
}
const filteredRankings = computed(() => filterTableRows(rankings.value.filter(matchesRankingScope), columnFilters.value, {
  modes: rankingFilterModes,
  valueResolver: rankingFilterValue,
}))

const sortedRankings = computed(() => [...filteredRankings.value].sort((a, b) => {
  if (sortMode.value === 'count') return b.transaction_count - a.transaction_count
  if (sortMode.value === 'recent') return String(b.last_transaction_date || '').localeCompare(String(a.last_transaction_date || ''))
  return Number(b.total_amount) - Number(a.total_amount)
}))
const pagedRankings = computed(() => sortedRankings.value.slice((currentPage.value - 1) * pageSize, currentPage.value * pageSize))

const summary = computed(() => filteredRankings.value.reduce((acc, item) => {
  acc.count += item.transaction_count
  acc.income += Number(item.income_amount || 0)
  acc.expense += Number(item.expense_amount || 0)
  return acc
}, { count: 0, income: 0, expense: 0 }))

const unknownSummary = computed(() => unknownRows.value.reduce((acc, item) => {
  acc.count += item.transaction_count
  acc.amount += Number(item.total_amount || 0)
  return acc
}, { count: 0, amount: 0 }))

const platformSummary = computed(() => platformRows.value.reduce((acc, item) => {
  acc.count += item.transaction_count
  acc.amount += Number(item.total_amount || 0)
  return acc
}, { count: 0, amount: 0 }))

async function loadProjects() {
  projects.value = await fetchProjects()
  projectId.value = resolveProjectId(projects.value, route.query.project_id)
  await loadAccounts()
}

async function loadAccounts() {
  if (!projectId.value) { accounts.value = []; people.value = []; organizations.value = []; scopeId.value = ''; personId.value = ''; personAccountNumber.value = ''; organizationId.value = ''; organizationAccountNumber.value = ''; return }
  rememberProjectId(projectId.value)
  const loadingProjectId = projectId.value
  accounts.value = []
  people.value = []
  organizations.value = []
  scopeId.value = ''
  personId.value = ''
  personAccountNumber.value = ''
  organizationId.value = ''
  organizationAccountNumber.value = ''
  rankings.value = []
  const results = await Promise.allSettled([
    fetchTransactionAccounts(loadingProjectId),
    fetchPersonSummaries(loadingProjectId),
    fetchOrganizationSummaries(loadingProjectId),
  ])
  if (projectId.value !== loadingProjectId) return
  if (results.every(result => result.status === 'rejected')) ElMessage.error('人员、单位机构和账户范围加载失败')
  if (results[0].status === 'fulfilled') accounts.value = results[0].value
  if (results[1].status === 'fulfilled') people.value = results[1].value
  if (results[2].status === 'fulfilled') organizations.value = results[2].value
  scopeId.value = accounts.value[0]?.account_number || ''
  personId.value = people.value[0]?.person_id || ''
  personAccountNumber.value = personAccounts.value[0]?.account_number || ''
  organizationId.value = organizations.value[0]?.organization_id || ''
  organizationAccountNumber.value = organizationAccounts.value[0]?.account_number || ''
  await loadRankings()
}

async function loadRankings() {
  if (!projectId.value || !requestScopeId.value) { rankings.value = []; unknownRows.value = []; platformRows.value = []; return }
  loading.value = true
  try {
    const [items, withUnknown] = await Promise.all([
      fetchCounterpartyRankings(projectId.value, requestScopeType.value, requestScopeId.value, includeUnknown.value, includeInternal.value, includePlatform.value),
      fetchCounterpartyRankings(projectId.value, requestScopeType.value, requestScopeId.value, true, false, true)
    ])
    rankings.value = items
    unknownRows.value = withUnknown.filter(item => item.object_type === 'unknown')
    platformRows.value = withUnknown.filter(item => ['platform', 'channel'].includes(item.object_type))
  } catch (error) {
    showError(error, '加载交易对手失败')
  } finally {
    loading.value = false
  }
}

async function toggleUnknown(){includeUnknown.value=!includeUnknown.value;currentPage.value=1;await loadRankings()}
async function togglePlatform(){includePlatform.value=!includePlatform.value;currentPage.value=1;await loadRankings()}
async function openDetail(row: CounterpartyRanking) {
  selected.value = row; detailVisible.value = true; detailLoading.value = true; detailTransactions.value = []; detailTotal.value = 0
  try {
    const result = await fetchCounterpartyTransactions(projectId.value, requestScopeType.value, requestScopeId.value, row.group_key)
    detailTransactions.value = result.items; detailTotal.value = result.total
  } catch (error) { showError(error, '加载交易对象明细失败') } finally { detailLoading.value = false }
}
function handleScopeChange() {
  if (scopeType.value === 'person') {
    personId.value = personId.value || people.value[0]?.person_id || ''
    personAccountNumber.value = personAccounts.value[0]?.account_number || ''
  }
  if (scopeType.value === 'organization') {
    organizationId.value = organizationId.value || organizations.value[0]?.organization_id || ''
    organizationAccountNumber.value = organizationAccounts.value[0]?.account_number || ''
  }
  if (scopeType.value === 'account') scopeId.value = scopeId.value || accounts.value[0]?.account_number || ''
  loadRankings()
}
function handlePersonChange() {
  personAccountNumber.value = personAccounts.value[0]?.account_number || ''
  loadRankings()
}
function handlePersonAccountModeChange() {
  if (personAccountMode.value === 'account' && !personAccountNumber.value) {
    personAccountNumber.value = personAccounts.value[0]?.account_number || ''
  }
  loadRankings()
}
function handleOrganizationChange() {
  organizationAccountNumber.value = organizationAccounts.value[0]?.account_number || ''
  loadRankings()
}
function handleOrganizationAccountModeChange() {
  if (organizationAccountMode.value === 'account' && !organizationAccountNumber.value) {
    organizationAccountNumber.value = organizationAccounts.value[0]?.account_number || ''
  }
  loadRankings()
}
function organizationTypeLabel(value: string) {
  return ({
    company: '企业', government: '政府及财政单位', collective: '村集体或基层组织',
    institution: '事业单位', social_organization: '社会组织', other: '其他组织',
  } as Record<string, string>)[value] || '单位机构'
}
function rowIndex(index: number) { return (currentPage.value - 1) * pageSize + index + 1 }
function signedMoney(value: string | number) { const amount = Number(value || 0); return `${amount > 0 ? '+' : ''}${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} 元` }
function objectLabel(type: string) { return ({ identified: '已识别对象', organization: '单位/机构', merchant: '商户', platform: '支付渠道', channel: '现金渠道', unknown: '未识别记录', internal: '项目内账户', same_owner: '本人/同名账户' } as Record<string, string>)[type] || '待确认' }
function objectTag(type: string) { return type === 'unknown' ? 'warning' : type === 'platform' || type === 'channel' ? 'info' : type === 'internal' || type === 'same_owner' ? 'success' : 'primary' }
function directionLabel(value: string) { return ({ income: '对方转入', expense: '向对方转出', both: '双向往来' } as Record<string, string>)[value] || value }
function directionTag(value: string) { return value === 'income' ? 'success' : value === 'expense' ? 'danger' : 'primary' }
function sortIncome(a: CounterpartyRanking, b: CounterpartyRanking) { return Number(a.income_amount) - Number(b.income_amount) }
function sortExpense(a: CounterpartyRanking, b: CounterpartyRanking) { return Number(a.expense_amount) - Number(b.expense_amount) }
function sortTotal(a: CounterpartyRanking, b: CounterpartyRanking) { return Number(a.total_amount) - Number(b.total_amount) }
function sortMax(a: CounterpartyRanking, b: CounterpartyRanking) { return Number(a.max_transaction_amount) - Number(b.max_transaction_amount) }
function shortId(value?: string) { return value ? value.slice(0, 8) : '-' }
function optionLabel(field: string, value: string) { return field === 'direction' ? directionLabel(value) : value || '空白' }
function columnOptions(field: string) {
  return buildTableFilterOptions(rankingRowsForOptions(field),field,{valueResolver:rankingFilterValue,label:value=>optionLabel(field,value)})
}
function numericColumnOptions(field: string, fractionDigits = 2) {
  return buildTableFilterOptions(rankingRowsForOptions(field),field,{mode:'number',label:value=>Number(value).toLocaleString('zh-CN',{minimumFractionDigits:fractionDigits,maximumFractionDigits:fractionDigits})})
}
function showError(error: unknown, fallback: string) { ElMessage.error(apiErrorText(error,fallback)) }

watch([keyword, direction, sortMode, includePlatform, columnFilters], () => { currentPage.value = 1 }, { deep: true })
onMounted(loadProjects)
</script>

<style scoped>
.counterparty-page{min-width:980px}.header{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:16px}.header h2{margin:0 0 6px}.control-band{padding:14px 16px;border:1px solid light-dark(#dce5f0, var(--app-border));background:light-dark(#f7f9fc, var(--app-surface));margin-bottom:12px}.control-band .el-form-item{margin-bottom:10px}.control-band .el-select{width:300px}.control-band .organization-select{width:420px}.control-band .subject-account-select{width:390px}.scope-warning{margin-left:10px;color:light-dark(#b87318, var(--app-warning));font-size:12px;white-space:nowrap}.control-band .el-input{width:260px}.filter-line{display:flex;align-items:center;gap:22px}.quality-notice{display:flex;align-items:center;gap:8px;padding:9px 12px;margin-bottom:12px;border-left:3px solid light-dark(#e6a23c, var(--app-warning));background:light-dark(#fff9ed, var(--app-warning-soft));color:light-dark(#705b2f, var(--app-warning));transition:background .15s,border-color .15s}.quality-notice.expanded{border-color:light-dark(#bd7b16, var(--app-warning));background:light-dark(#fff4dc, var(--app-warning-soft))}.quality-notice.channel-notice{border-left-color:light-dark(#6b94c8, var(--app-link));background:light-dark(#f2f7fd, var(--app-surface));color:light-dark(#405b7b, var(--app-link))}.quality-notice.channel-notice.expanded{border-color:light-dark(#3977b9, var(--app-link));background:light-dark(#e9f3ff, var(--app-surface))}.quality-notice>span{min-width:0;flex:1}.quality-notice .el-button{margin-left:4px;white-space:nowrap}.metrics{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid light-dark(#dce5f0, var(--app-border));margin-bottom:12px}.metrics>div{padding:12px 16px;border-right:1px solid light-dark(#e3e9f1, var(--app-border))}.metrics>div:last-child{border-right:0}.metrics span{display:block;font-size:12px;color:light-dark(#718096, var(--app-muted));margin-bottom:5px}.metrics strong{font-size:20px;color:light-dark(#243b5a, var(--app-link))}.income{color:light-dark(#16845b, var(--app-positive))!important}.expense{color:light-dark(#d74e48, var(--app-negative))!important}.money{font-variant-numeric:tabular-nums}.name-cell strong{display:block;margin-bottom:6px;color:light-dark(#263b57, var(--app-link))}.source-note{margin-left:7px;font-size:12px;color:light-dark(#748399, var(--app-muted))}.merged-note{display:block;color:light-dark(#3477b9, var(--app-link));margin-top:3px}.summary-list{display:flex;flex-direction:column;gap:3px;max-height:66px;overflow:hidden}.summary-list>span{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:light-dark(#56657a, var(--app-muted))}.summary-list small{margin-left:5px;color:light-dark(#8794a5, var(--app-muted))}.pagination-bar{display:flex;justify-content:space-between;align-items:center;padding:12px 4px;color:light-dark(#6c7b90, var(--app-muted))}.detail-title{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid light-dark(#e5eaf1, var(--app-border));padding-bottom:14px;margin-bottom:16px}.detail-title h3{margin:0}.detail-summaries{border-top:1px solid light-dark(#e5eaf1, var(--app-border));margin-bottom:16px}.detail-summaries>div{display:flex;justify-content:space-between;gap:15px;padding:10px 0;border-bottom:1px solid light-dark(#edf1f5, var(--app-border))}.detail-summaries span{color:light-dark(#536174, var(--app-muted))}.detail-summaries b{white-space:nowrap;color:light-dark(#2b405e, var(--app-link))}.detail-count{padding:8px 12px;border-left:3px solid light-dark(#4d82bd, var(--app-link));background:light-dark(#f3f7fc, var(--app-surface));color:light-dark(#5b6d84, var(--app-muted));margin-bottom:9px}.el-alert+.el-alert{margin-top:10px}h4{margin:20px 0 8px}:deep(.el-table__row){cursor:pointer}:deep(.el-table th .cell){padding-left:8px;padding-right:8px}@media(max-width:1200px){.metrics{grid-template-columns:repeat(2,1fr)}.metrics>div:nth-child(2){border-right:0}.filter-line{flex-wrap:wrap}.control-band .organization-select,.control-band .subject-account-select{width:320px}}
</style>
<style scoped>
.counterparty-page{min-width:0!important}.counterparty-page .filter-line{flex-wrap:wrap!important}
.control-band{border-left:0;border-right:0;background:light-dark(#f5f7f6, var(--app-surface))}
@media(max-width:760px){
  .filter-line{gap:8px}
  .control-band :deep(.el-form-item){width:100%}
  .control-band :deep(.el-form-item__label){width:100%;justify-content:flex-start;height:auto;line-height:22px;margin-bottom:4px}
  .control-band :deep(.el-form-item){display:block}
  .control-band :deep(.el-form-item__content){display:block;min-width:0}
  .control-band .el-select,.control-band .el-input{width:100%}
  .quality-notice{align-items:flex-start;flex-wrap:wrap}
  .quality-notice>span{flex:1 1 calc(100% - 30px);line-height:1.6}
  .quality-notice .el-button{margin-left:22px}
  .metrics>div{padding:12px 10px;min-width:0}
  .metrics strong{font-size:16px;overflow-wrap:anywhere}
  .scope-warning{margin-left:0;white-space:normal}
  .pagination-bar{flex-wrap:wrap;gap:10px}
}
</style>

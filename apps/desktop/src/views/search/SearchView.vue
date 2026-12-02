<template>
  <div class="section">
    <div class="header">
      <div>
        <h2>{{ pageTitle('/search') }}</h2>
      </div>
    </div>

    <el-tabs v-model="searchMode" class="search-mode">
      <el-tab-pane label="条件搜索" name="filters">
    <el-form class="search-form" label-position="top" @submit.prevent="runSearch">
      <el-form-item label="关键词">
        <el-input v-model="filters.keyword" clearable placeholder="姓名、账号、公司、摘要或流水号" @keyup.enter="runSearch" />
      </el-form-item>
      <el-form-item label="项目">
        <el-select v-model="filters.project_id" clearable filterable placeholder="全部项目">
          <el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="日期范围">
        <DateRangeField v-model="dateRange" />
      </el-form-item>
      <el-form-item label="金额范围">
        <div class="amount-range">
          <el-input-number v-model="filters.min_amount" :min="0" :controls="false" placeholder="最小金额" />
          <span>至</span>
          <el-input-number v-model="filters.max_amount" :min="0" :controls="false" placeholder="最大金额" />
        </div>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="loading" @click="runSearch">搜索</el-button>
        <el-button @click="resetSearch">重置</el-button>
      </el-form-item>
    </el-form>
      </el-tab-pane>
      <el-tab-pane label="自然语言查询" name="natural">
    <div class="natural-query"><div><h3>自然语言查询</h3><p class="muted">先展示系统理解的条件，确认后执行；仅查询当前项目已通过校验的流水。</p></div><el-select v-model="naturalProjectId" filterable placeholder="选择项目"><el-option v-for="project in projects" :key="project.id" :label="project.project_name" :value="project.id" /></el-select><el-input v-model="naturalText" placeholder="例如：查询张某收到王某资金后3天内转给李某的交易" /><el-button type="primary" :loading="naturalLoading" :disabled="!naturalProjectId || !naturalText" @click="interpretNatural">理解查询</el-button></div>
    <el-alert v-if="naturalPlan" class="natural-plan" type="info" :closable="false"><template #title>查询条件：主体 {{ naturalPlan.conditions.entities.join('、') || '不限' }}，方向 {{ naturalPlan.conditions.direction || '不限' }}，金额下限 {{ naturalPlan.conditions.min_amount || '不限' }}，时间窗口 {{ naturalPlan.conditions.time_window_days || '不限' }} 天 <el-button link type="primary" @click="executeNatural">确认执行</el-button></template></el-alert>
      </el-tab-pane>
    </el-tabs>

    <div class="result-bar"><div class="result-summary"><el-tag effect="plain">{{ resultSource }}</el-tag><strong>{{ filteredItems.length }}</strong><span>条结果</span></div><el-segmented v-model="resultType" :options="resultTypeOptions" /></div>
    <el-table :data="filteredItems" stripe v-loading="loading" empty-text="暂无搜索结果" height="calc(100vh - 390px)" @row-click="openResult">
      <el-table-column prop="result_type" label="类型" width="100">
        <template #default="scope"><el-tag effect="plain">{{ resultTypeLabel(scope.row.result_type) }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="project_name" label="项目" min-width="160">
        <template #default="scope">{{ scope.row.result_type === 'project' ? `${scope.row.project_name}（${scope.row.project_code}）` : `${scope.row.project_name}（${scope.row.project_code}）` }}</template>
      </el-table-column>
      <el-table-column label="匹配内容" min-width="230"><template #default="scope"><strong>{{ primaryText(scope.row) }}</strong><div class="secondary">{{ secondaryText(scope.row) }}</div></template></el-table-column>
      <el-table-column prop="transaction_date" label="日期" width="110"><template #default="scope">{{ scope.row.transaction_date || scope.row.created_at?.slice(0,10) || '-' }}</template></el-table-column>
      <el-table-column prop="transaction_amount" label="金额" width="130">
        <template #default="scope">{{ scope.row.result_type === 'transaction' ? (scope.row.income_amount !== '0.00' ? `收入 ${scope.row.income_amount}` : `支出 ${scope.row.expense_amount}`) : '-' }}</template>
      </el-table-column>
      <el-table-column prop="transaction_summary" label="摘要" min-width="160" show-overflow-tooltip>
        <template #default="scope">{{ scope.row.result_type === 'transaction' ? scope.row.transaction_summary || '-' : '-' }}</template>
      </el-table-column>
      <el-table-column prop="source_row" label="原始定位" width="170">
        <template #default="scope">{{ scope.row.result_type === 'transaction' ? `${scope.row.source_filename || scope.row.source_file_id} / 第${scope.row.source_page || '-'}页 / 第${scope.row.source_row || '-'}行` : '-' }}</template>
      </el-table-column>
    </el-table>
    <el-drawer v-model="detailVisible" title="搜索结果详情" size="520px"><template v-if="selectedResult"><el-descriptions :column="1" border><el-descriptions-item label="类型">{{ resultTypeLabel(selectedResult.result_type) }}</el-descriptions-item><el-descriptions-item label="项目">{{ selectedResult.project_name }}</el-descriptions-item><el-descriptions-item label="匹配内容">{{ primaryText(selectedResult) }}</el-descriptions-item><el-descriptions-item label="相关信息">{{ secondaryText(selectedResult) }}</el-descriptions-item><el-descriptions-item v-if="selectedResult.result_type==='transaction'" label="交易金额">{{ selectedResult.income_amount !== '0.00' ? `收入 ${selectedResult.income_amount}` : `支出 ${selectedResult.expense_amount}` }}</el-descriptions-item><el-descriptions-item v-if="selectedResult.source_filename" label="原始定位">{{ selectedResult.source_filename }} / 第{{ selectedResult.source_page || '-' }}页 / 第{{ selectedResult.source_row || '-' }}行</el-descriptions-item></el-descriptions></template></el-drawer>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="selectedResult?.project_id || naturalProjectId" :transaction="evidenceTransaction"/>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import axios from 'axios'
import { executeNaturalQuery, fetchProjects, interpretNaturalQuery, searchProjectData } from '../../api/projects'
import type { Project, SearchResult } from '../../types/project'
import type { TransactionPreview } from '../../types/project'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import DateRangeField from '../../components/DateRangeField.vue'

const projects = ref<Project[]>([])
const dateRange = ref<string[]>([])
const filters = reactive<{ keyword: string; project_id?: string; min_amount?: number; max_amount?: number }>({ keyword: '' })
const result = ref<SearchResult>({ total: 0, items: [] })
const loading = ref(false)
const naturalProjectId = ref('')
const naturalText = ref('')
const naturalPlan = ref<any>(null)
const naturalLoading = ref(false)
const resultSource = ref('条件搜索')
const searchMode=ref('filters');const resultType=ref('all');const detailVisible=ref(false);const selectedResult=ref<any>(null)
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
const resultTypeOptions=computed(()=>[{label:`全部 ${result.value.total}`,value:'all'},{label:`交易 ${result.value.items.filter((x:any)=>x.result_type==='transaction').length}`,value:'transaction'},{label:`人员 ${result.value.items.filter((x:any)=>x.result_type==='person').length}`,value:'person'},{label:`公司 ${result.value.items.filter((x:any)=>x.result_type==='company').length}`,value:'company'},{label:`账户 ${result.value.items.filter((x:any)=>x.result_type==='account').length}`,value:'account'},{label:`材料 ${result.value.items.filter((x:any)=>x.result_type==='source_file').length}`,value:'source_file'}])
const filteredItems=computed(()=>resultType.value==='all'?result.value.items:result.value.items.filter((x:any)=>x.result_type===resultType.value))
function resultTypeLabel(value:string){return ({project:'项目',transaction:'交易',person:'人员',company:'公司',account:'账户',source_file:'原始材料'} as any)[value]||value}
function primaryText(row:any){return row.result_type==='transaction'?(row.counterparty_name||row.account_name||'未识别交易'):row.person_name||row.company_name||row.account_number||row.original_filename||row.project_name||'-'}
function secondaryText(row:any){return row.result_type==='transaction'?`${row.account_name||''} ${row.account_number||''} · ${row.counterparty_account||''}`:row.role_tag||row.short_name||row.bank_name||row.description||row.file_type||'-'}
function openResult(row:any){selectedResult.value=row;if(row.result_type==='transaction'){evidenceTransaction.value=row;evidenceVisible.value=true}else detailVisible.value=true}

async function runSearch() {
  loading.value = true
  try {
    result.value = await searchProjectData({
      keyword: filters.keyword || undefined,
      project_id: filters.project_id,
      start_date: dateRange.value[0],
      end_date: dateRange.value[1],
      min_amount: filters.min_amount,
      max_amount: filters.max_amount
    })
    resultSource.value = '条件搜索'
    resultType.value = 'all'
  } catch (error) {
    ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '搜索失败' : '搜索失败')
  } finally {
    loading.value = false
  }
}

function resetSearch() {
  filters.keyword = ''
  filters.project_id = undefined
  filters.min_amount = undefined
  filters.max_amount = undefined
  dateRange.value = []
  runSearch()
}

async function interpretNatural() {
  naturalLoading.value = true
  try { naturalPlan.value = await interpretNaturalQuery(naturalProjectId.value, naturalText.value) }
  catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '理解查询失败' : '理解查询失败') }
  finally { naturalLoading.value = false }
}

async function executeNatural() {
  if (!naturalPlan.value) return
  naturalLoading.value = true
  try { const data = await executeNaturalQuery(naturalProjectId.value, naturalPlan.value.conditions); result.value = { total: data.count, items: data.items.map((item: any) => ({ ...item, result_type: 'transaction', project_name: projects.value.find((project) => project.id === naturalProjectId.value)?.project_name || '', project_code: '' })) }; resultSource.value = '自然语言查询'; resultType.value = 'all'; ElMessage.success(`已执行自然语言查询，返回 ${data.count} 条交易`) }
  catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '执行查询失败' : '执行查询失败') }
  finally { naturalLoading.value = false }
}

onMounted(async () => {
  projects.value = await fetchProjects()
  naturalProjectId.value = projects.value[0]?.id || ''
  await runSearch()
})
</script>

<style scoped>
.header { margin-bottom: 8px; }.search-mode:deep(.el-tabs__item){height:46px}
.search-form { display: grid; grid-template-columns:minmax(260px,1.2fr) minmax(220px,1fr) minmax(320px,1.2fr) minmax(290px,1fr) auto; gap:14px; align-items:end; padding:14px 0; }
.search-form .el-form-item { margin-bottom:0 }.search-form .el-input,.search-form .el-select,.search-form .el-date-editor{width:100%}
.amount-range { display: flex; align-items: center; gap: 8px; }
.amount-range .el-input-number { width: 140px; }
.result-bar {display:flex;align-items:center;justify-content:space-between;color:light-dark(#6b7a90, var(--app-muted));margin:14px 0 10px}.result-summary{display:flex;align-items:center;gap:7px}.result-bar strong{font-size:20px;color:light-dark(#2369ad, var(--app-link));margin-left:4px}.secondary{margin-top:4px;color:light-dark(#7b8798, var(--app-muted));font-size:12px}.natural-query { display:grid; grid-template-columns:auto 200px minmax(260px,1fr) auto; gap:10px; align-items:center; padding:18px 0; }.natural-query h3 { margin:0 0 4px; font-size:15px; }.natural-query p { margin:0; font-size:12px; }.natural-plan { margin-bottom:14px; }
h2 { margin: 0 0 10px; }
@media(max-width:1300px){.search-form{grid-template-columns:repeat(2,1fr)}.natural-query{grid-template-columns:1fr}}
@media(max-width:760px){.search-form{grid-template-columns:minmax(0,1fr)}.amount-range .el-input-number{width:calc((100% - 32px)/2)}.result-bar{align-items:flex-start;flex-wrap:wrap;gap:10px}.natural-query{grid-template-columns:minmax(0,1fr)}}
</style>

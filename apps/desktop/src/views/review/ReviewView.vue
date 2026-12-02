<template>
  <div class="section review-page">
    <div v-if="!embedded" class="header">
      <div>
        <h2>人工复核</h2>
        <p class="muted">系统把握不足的字段、余额异常和解析错误会进入这里。复核通过后才进入正式分析。</p>
      </div>
      <el-button :icon="RefreshCw" :disabled="!currentProjectId" @click="loadTasks">刷新</el-button>
    </div>

    <el-form label-width="96px" class="toolbar review-toolbar">
      <el-form-item v-if="!embedded" label="项目">
        <el-select v-model="localProjectId" placeholder="请选择项目" filterable @change="loadTasks">
          <el-option
            v-for="project in projects"
            :key="project.id"
            :label="`${project.project_name}（${project.project_code}）`"
            :value="project.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="状态">
        <el-segmented v-model="statusFilter" :options="statusOptions" @change="handleStatusChange" />
      </el-form-item>
    </el-form>

    <div v-if="selectedTasks.length" class="batch-toolbar">
      <div><strong>当前页已选 {{ selectedTasks.length }} 项</strong><span>批量操作只处理已勾选的问题，不会修改原始文件。</span></div>
      <div>
        <el-button type="primary" :loading="batchUpdating" @click="batchSetStatus('confirmed')">批量通过</el-button>
        <el-button type="warning" plain :loading="batchUpdating" @click="batchSetStatus('false_positive')">批量标为误报</el-button>
        <el-button text @click="clearTaskSelection">取消选择</el-button>
      </div>
    </div>

    <el-table ref="taskTableRef" :data="tasks" :max-height="compact ? 520 : 580" empty-text="当前状态暂无复核事项" stripe v-loading="loading" row-key="id" @row-click="openEvidence" @selection-change="selectedTasks = $event">
      <el-table-column type="selection" width="48" />
      <el-table-column prop="issue_title" label="需要核对的问题" min-width="220">
        <template #default="{ row }"><div class="issue-title">{{ row.issue_title || '需要人工核对' }}</div><div class="issue-code">{{ issueCategory(row.issue_type) }}</div></template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="110">
        <template #default="{ row }">
          <el-tag :type="tagType(row.status)">{{ statusText(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="original_filename" label="原始文件" min-width="170" />
      <el-table-column prop="transaction.source_row" label="定位" width="110">
        <template #default="{ row }">
          第 {{ row.transaction?.source_row || '-' }} 行
        </template>
      </el-table-column>
      <el-table-column prop="transaction.transaction_date" label="交易信息" min-width="300">
        <template #default="{ row }">
          <div class="tx-line">
            <strong>{{ row.transaction?.transaction_date || '-' }}</strong>
            <span>收入 {{ row.transaction?.income_amount || '0.00' }}</span>
            <span>支出 {{ row.transaction?.expense_amount || '0.00' }}</span>
            <span>余额 {{ row.transaction?.balance || '-' }}</span>
          </div>
          <div class="muted">
            对手：{{ row.transaction?.counterparty_name || '-' }}；账号：{{ row.transaction?.counterparty_account || '-' }}；开户行：{{ row.transaction?.counterparty_bank || '-' }}；摘要：{{ row.transaction?.transaction_summary || '-' }}
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="issue_summary" label="问题说明" min-width="390">
        <template #default="{ row }">
          <div class="issue-summary">{{ row.issue_summary || row.issue_detail }}</div>
          <div class="review-suggestion"><strong>建议核对：</strong>{{ row.review_suggestion }}</div>
          <el-popover placement="top" :width="440" trigger="click"><template #reference><el-button link class="technical-link" @click.stop>查看系统计算依据</el-button></template><div class="technical-detail">{{ row.technical_detail || row.issue_detail || '无' }}</div></el-popover>
        </template>
      </el-table-column>
      <el-table-column prop="confidence" label="识别把握" width="105"><template #default="{row}">{{ confidenceText(row) }}</template></el-table-column>
      <el-table-column label="操作" width="180" fixed="right">
        <template #default="{ row }">
          <el-button type="success" link :disabled="!row.transaction" @click.stop="openEdit(row)">修改</el-button>
          <el-button type="primary" link :disabled="row.status === 'confirmed'" @click.stop="setStatus(row, 'confirmed')">通过</el-button>
          <el-button type="warning" link :disabled="row.status === 'false_positive'" @click.stop="setStatus(row, 'false_positive')">误报</el-button>
        </template>
      </el-table-column>
    </el-table>
    <div class="pagination-wrap">
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :total="totalTasks"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next, jumper"
        @current-change="loadTasks"
        @size-change="handlePageSizeChange"
      />
    </div>

    <el-dialog v-model="editVisible" title="修改交易字段" width="720px">
      <el-alert
        title="这里只修改标准化结果，原始文件和原始文本不会被改动。"
        type="info"
        show-icon
        :closable="false"
        class="edit-alert"
      />
      <el-form :model="editForm" label-width="100px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="交易日期">
              <el-input v-model="editForm.transaction_date" placeholder="YYYY-MM-DD" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="交易时间">
              <el-input v-model="editForm.transaction_time" placeholder="HH:mm:ss" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="收入">
              <el-input v-model="editForm.income_amount" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="支出">
              <el-input v-model="editForm.expense_amount" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="余额">
              <el-input v-model="editForm.balance" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="本方户名">
              <el-input v-model="editForm.account_name" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="本方账号">
              <el-input v-model="editForm.account_number" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="银行">
              <el-input v-model="editForm.bank_name" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="交易对手">
              <el-input v-model="editForm.counterparty_name" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="对方账号">
              <el-input v-model="editForm.counterparty_account" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="对方开户行">
              <el-input v-model="editForm.counterparty_bank" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="摘要">
              <el-input v-model="editForm.transaction_summary" type="textarea" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingEdit" @click="saveCorrection">保存并通过</el-button>
      </template>
    </el-dialog>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="currentProjectId" :transaction="evidenceTransaction"/>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import axios from 'axios'
import { RefreshCw } from '@lucide/vue'
import { useCompactViewport } from '../../utils/useCompactViewport'
import { correctReviewTask, fetchProjects, fetchReviewTasks, updateReviewTask } from '../../api/projects'
import type { Project, ReviewTask, TransactionPreview } from '../../types/project'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import { runBatch } from '../../utils/batch'

const props = withDefaults(defineProps<{ embedded?: boolean; projectId?: string; active?: boolean }>(), {
  embedded: false,
  projectId: '',
  active: true,
})
const projects = ref<Project[]>([])
const tasks = ref<ReviewTask[]>([])
const localProjectId = ref('')
const currentProjectId=computed(()=>props.projectId||localProjectId.value)
const loading = ref(false)
const batchUpdating = ref(false)
const taskTableRef = ref()
const selectedTasks = ref<ReviewTask[]>([])
const savingEdit = ref(false)
const editVisible = ref(false)
const editingTask = ref<ReviewTask | null>(null)
const statusFilter = ref('pending')
const currentPage = ref(1)
const pageSize = ref(50)
const totalTasks = ref(0)
const editForm = ref<Partial<TransactionPreview>>({})
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
const compact = useCompactViewport()

function openEvidence(task:ReviewTask){if(task.transaction){evidenceTransaction.value=task.transaction;evidenceVisible.value=true}}
const statusOptions = [
  { label: '待复核', value: 'pending' },
  { label: '已通过', value: 'confirmed' },
  { label: '误报', value: 'false_positive' },
  { label: '全部', value: 'all' }
]
function issueCategory(value:string){return ({BALANCE_SERIES_UNRELIABLE:'余额记录完整性',BALANCE_CONTINUITY:'单笔余额核算',DIRECTION_CONFLICT:'收支方向',LOW_CONFIDENCE:'字段识别',PARSE_ERROR:'原始行解析',ROW_PARSE_ERROR:'原始行解析'} as Record<string,string>)[value]||'其他核对事项'}
function confidenceText(row:ReviewTask){if(!row.confidence||Number(row.confidence)<=0)return'不适用';return`${Math.round(Number(row.confidence)*100)}%`}

async function loadProjects() {
  projects.value = await fetchProjects()
  if (!currentProjectId.value && projects.value.length) {
    localProjectId.value = projects.value[0].id
  }
  if (currentProjectId.value) await loadTasks()
}

async function loadTasks() {
  if (!currentProjectId.value) return
  loading.value = true
  try {
    const result = await fetchReviewTasks(
      currentProjectId.value,
      statusFilter.value === 'all' ? undefined : statusFilter.value,
      currentPage.value,
      pageSize.value
    )
    tasks.value = result.items
    totalTasks.value = result.total
  } catch (error) {
    showError(error, '加载复核任务失败')
  } finally {
    loading.value = false
  }
}

function handlePageSizeChange() {
  currentPage.value = 1
  loadTasks()
}

function handleStatusChange() {
  currentPage.value = 1
  loadTasks()
}

async function setStatus(task: ReviewTask, status: string) {
  try {
    await updateReviewTask(currentProjectId.value, task.id, { status })
    ElMessage.success('复核状态已更新')
    await loadTasks()
  } catch (error) {
    showError(error, '更新复核状态失败')
  }
}

function clearTaskSelection() {
  taskTableRef.value?.clearSelection()
  selectedTasks.value = []
}

async function batchSetStatus(status: 'confirmed' | 'false_positive') {
  const targets = selectedTasks.value.filter((task) => task.status !== status)
  if (!targets.length) return ElMessage.info('所选问题已经是该状态')
  const action = status === 'confirmed' ? '通过' : '标为误报'
  try {
    await ElMessageBox.confirm(`确定将当前页选中的 ${targets.length} 项问题批量${action}吗？`, `批量${action}`, {
      type: status === 'confirmed' ? 'info' : 'warning',
      confirmButtonText: `确认${action}`,
      cancelButtonText: '取消'
    })
  } catch { return }

  batchUpdating.value = true
  try {
    const result = await runBatch(targets, (task) => updateReviewTask(currentProjectId.value, task.id, { status }), 5)
    clearTaskSelection()
    await loadTasks()
    if (result.failed.length) ElMessage.warning(`已处理 ${result.succeeded.length} 项，${result.failed.length} 项失败，请重新勾选后重试`)
    else ElMessage.success(`已批量${action} ${result.succeeded.length} 项`)
  } finally {
    batchUpdating.value = false
  }
}

function openEdit(task: ReviewTask) {
  if (!task.transaction) return
  editingTask.value = task
  editForm.value = {
    transaction_date: task.transaction.transaction_date || '',
    transaction_time: task.transaction.transaction_time || '',
    account_name: task.transaction.account_name || '',
    account_number: task.transaction.account_number || '',
    bank_name: task.transaction.bank_name || '',
    income_amount: task.transaction.income_amount || '0.00',
    expense_amount: task.transaction.expense_amount || '0.00',
    balance: task.transaction.balance || '',
    counterparty_name: task.transaction.counterparty_name || '',
    counterparty_account: task.transaction.counterparty_account || '',
    counterparty_bank: task.transaction.counterparty_bank || '',
    transaction_summary: task.transaction.transaction_summary || ''
  }
  editVisible.value = true
}

async function saveCorrection() {
  if (!editingTask.value) return
  savingEdit.value = true
  try {
    await correctReviewTask(currentProjectId.value, editingTask.value.id, editForm.value)
    ElMessage.success('交易已修正并通过复核')
    editVisible.value = false
    await loadTasks()
  } catch (error) {
    showError(error, '保存修正失败')
  } finally {
    savingEdit.value = false
  }
}

function statusText(status: string) {
  return {
    pending: '待复核',
    confirmed: '已通过',
    false_positive: '误报'
  }[status] || status
}

function tagType(status: string) {
  if (status === 'confirmed') return 'success'
  if (status === 'false_positive') return 'warning'
  return 'danger'
}

function showError(error: unknown, fallback: string) {
  if (axios.isAxiosError(error)) {
    ElMessage.error(error.response?.data?.detail || fallback)
  } else {
    ElMessage.error(fallback)
  }
}

onMounted(() => {
  if (props.embedded) {
    if (props.active) void loadTasks()
    return
  }
  void loadProjects()
})
watch([() => props.projectId, () => props.active], ([projectId, active], [previousProjectId]) => {
  if (projectId !== previousProjectId) currentPage.value = 1
  if (active) void loadTasks()
})
</script>

<style scoped>
.review-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.review-toolbar :deep(.el-form-item) { margin-bottom: 0; }
.review-page :deep(.el-table .el-table__row) { cursor: pointer; }
.header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 20px;
}

.toolbar {
  max-width: 760px;
  margin-bottom: 20px;
}
.batch-toolbar{display:flex;align-items:center;justify-content:space-between;gap:18px;margin:-6px 0 12px;padding:10px 12px;border:1px solid light-dark(#bfd5ec, var(--app-border));background:light-dark(#f3f8fe, var(--app-surface))}.batch-toolbar>div:first-child{display:grid;gap:3px}.batch-toolbar strong{color:light-dark(#2e5f91, var(--app-link));font-size:13px}.batch-toolbar span{color:light-dark(#748399, var(--app-muted));font-size:12px}.batch-toolbar>div:last-child{display:flex;align-items:center;gap:8px}

.tx-line {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.issue-title{color:light-dark(#263e5c, var(--app-link));font-weight:650;line-height:1.55}.issue-code{margin-top:4px;color:light-dark(#7b899b, var(--app-muted));font-size:12px}.issue-summary{color:light-dark(#3d5068, var(--app-muted));line-height:1.7}.review-suggestion{margin-top:7px;padding:7px 9px;border-left:3px solid light-dark(#79a6d4, var(--app-link));background:light-dark(#f4f8fc, var(--app-surface));color:light-dark(#5e7086, var(--app-muted));font-size:12px;line-height:1.6}.review-suggestion strong{color:light-dark(#315f8e, var(--app-link))}.technical-link{margin-top:4px;padding:0;color:light-dark(#74859a, var(--app-muted))}.technical-detail{color:light-dark(#53657b, var(--app-muted));line-height:1.7;white-space:normal;overflow-wrap:anywhere}
:deep(.el-table td.el-table__cell){vertical-align:top}.muted{line-height:1.55}

.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  padding: 18px 0 4px;
}

.edit-alert {
  margin-bottom: 16px;
}

h2 {
  margin: 0 0 6px;
}
</style>

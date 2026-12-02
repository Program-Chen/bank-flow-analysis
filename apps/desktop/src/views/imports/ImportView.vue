<template>
  <div class="import-page">
    <header class="page-header">
      <div>
        <h2>{{ pageTitle('/imports') }}</h2>
      </div>
      <div class="header-actions">
        <el-select v-model="projectId" placeholder="选择项目" filterable class="project-select" @change="loadFiles">
          <el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" />
        </el-select>
        <el-button :icon="ClipboardList" :disabled="!projectId" @click="requestListVisible=true">调取清单</el-button>
        <el-button type="primary" :icon="MagicStick" :loading="batchParsing" :disabled="!projectId || !pendingCount" @click="startPendingParse">
          自动识别待处理文件（{{ pendingCount }}）
        </el-button>
      </div>
    </header>

    <el-alert v-if="uploadErrors.length" type="error" title="材料登记失败明细" show-icon class="task-alert" @close="uploadErrors = []">
      <ul>
        <li v-for="(item, index) in uploadErrors" :key="index">{{ item.filename }}：{{ item.error }}</li>
      </ul>
    </el-alert>
    <el-alert
      v-if="batchTask"
      :type="batchTask.status === 'failed' ? 'error' : batchTask.status === 'completed' ? 'success' : 'info'"
      :closable="batchTask.status !== 'running'"
      show-icon
      class="task-alert"
    >
      <template #title>{{ batchTask.message }}</template>
      <el-progress v-if="batchTask.status === 'running'" :percentage="batchTask.progress || 0" :stroke-width="5" class="task-progress" />
    </el-alert>
    <div v-if="analysisState && analysisState.status !== 'current'" class="analysis-state-alert">
      <el-alert :title="analysisStateText" :type="analysisState.status === 'failed' ? 'error' : 'info'" :closable="false" show-icon>
        <template #default><span v-if="analysisState.last_reason">本次更新原因：{{ analysisState.last_reason }}</span></template>
      </el-alert>
      <el-button v-if="analysisState.status === 'failed' || analysisState.status === 'stale'" type="primary" plain :loading="retryingAnalysis" @click="retryAnalysis">{{ analysisState.status === 'failed' ? '重新更新分析' : '立即更新分析' }}</el-button>
    </div>

    <el-tabs v-model="activeTab" class="workspace-tabs">
      <el-tab-pane name="upload">
        <template #label><span class="tab-label"><el-icon><UploadFilled /></el-icon>上传文件</span></template>
        <section class="upload-workspace">
          <div class="upload-heading">
            <div>
              <h3>导入原始材料</h3>
              <p>单次最多 100 份，ZIP 会在本机解开后逐份处理</p>
            </div>
            <div class="format-list"><span>XLS/XLSX</span><span>CSV</span><span>PDF</span><span>JPG/PNG</span><span>ZIP</span></div>
          </div>
          <el-upload ref="uploadRef" :auto-upload="false" :show-file-list="true" :on-change="handleChange" :on-remove="handleRemove" multiple drag class="upload-zone">
            <el-icon class="upload-icon"><UploadFilled /></el-icon>
            <div class="upload-title">拖入文件或压缩包</div>
            <div class="upload-subtitle">也可点击此处选择文件</div>
          </el-upload>
          <div class="upload-actions">
            <div class="selection-status">
              <span class="selection-count">{{ selectedFiles.length }}</span>
              <span>份待导入材料</span>
              <span class="security-note">SHA-256 校验 · 原件只读留存</span>
            </div>
            <el-button type="primary" size="large" :icon="UploadFilled" :loading="uploading" :disabled="!selectedFiles.length || !projectId" @click="upload">
              导入并自动识别
            </el-button>
          </div>
        </section>
      </el-tab-pane>

      <el-tab-pane name="records">
        <template #label><span class="tab-label"><el-icon><Files /></el-icon>识别记录 <b>{{ files.length }}</b></span></template>
        <section class="records-workspace">
          <div class="record-toolbar">
            <el-radio-group v-model="recordFilter" size="small">
              <el-radio-button value="all">全部 {{ files.length }}</el-radio-button>
              <el-radio-button value="pending">待处理 {{ pendingCount }}</el-radio-button>
              <el-radio-button value="parsed">已入库 {{ parsedCount }}</el-radio-button>
              <el-radio-button value="review">待复核 {{ reviewCount }}</el-radio-button>
              <el-radio-button value="material">辅助资料 {{ materialCount }}</el-radio-button>
              <el-radio-button value="failed">失败 {{ failedCount }}</el-radio-button>
            </el-radio-group>
            <div class="record-actions">
              <template v-if="selectedRecordRows.length">
                <span class="batch-selection">已选 {{ selectedRecordRows.length }} 份</span>
                <el-button v-if="selectedPendingParseRows.length" type="primary" plain :loading="batchParsing" @click="batchParseSelected">
                  识别/重试（{{ selectedPendingParseRows.length }}）
                </el-button>
                <el-button v-if="selectedReparseRows.length" plain :loading="batchParsing" @click="batchReparseSelected">重新识别（{{ selectedReparseRows.length }}）</el-button>
                <el-button type="danger" plain :loading="batchDeleting" @click="batchDeleteSelected">删除所选</el-button>
                <el-button text @click="clearRecordSelection">取消选择</el-button>
              </template>
              <el-button :loading="loadingFiles" circle aria-label="刷新记录" title="刷新记录" @click="loadFiles"><el-icon><Refresh /></el-icon></el-button>
            </div>
          </div>
          <el-alert v-if="selectedRecordRows.length > selectedParsableRows.length" :title="`所选文件中有 ${selectedRecordRows.length - selectedParsableRows.length} 份正在处理或格式暂不支持，批量识别时会自动跳过。`" type="info" :closable="false" class="batch-hint"/>
          <el-table ref="recordTableRef" :data="filteredFiles" row-key="id" stripe highlight-current-row :max-height="compact ? undefined : 'max(240px, calc(100dvh - 310px))'" v-loading="loadingFiles" @row-click="selectFile" @selection-change="handleRecordSelection">
            <el-table-column type="selection" width="48" :selectable="isRecordSelectable" />
            <el-table-column v-if="compact" key="compact-file" prop="original_filename" label="材料" min-width="130" sortable>
              <template #default="{ row }">
                <button type="button" class="record-file" @click.stop="openDetails(row)">
                  <strong>{{ row.original_filename }}</strong>
                  <span>{{ statusLabel(row.import_status) }} · {{ row.transaction_count }} 笔有效交易</span>
                </button>
              </template>
            </el-table-column>
            <el-table-column v-else key="wide-file" prop="original_filename" label="文件名" min-width="300" sortable show-overflow-tooltip />
            <el-table-column v-if="!compact" prop="document_type" label="材料类别" width="145" sortable>
              <template #default="{ row }"><span>{{ documentLabel(row.document_type) }}</span></template>
            </el-table-column>
            <el-table-column v-if="!compact" prop="import_status" label="处理状态" width="145" sortable>
              <template #default="{ row }"><el-tag :type="statusType(row.import_status)" effect="light">{{ statusLabel(row.import_status) }}</el-tag></template>
            </el-table-column>
            <el-table-column v-if="!compact" prop="transaction_count" label="有效交易" width="130" align="right" sortable />
            <el-table-column v-if="!compact" prop="file_size" label="文件大小" width="130" align="right" sortable><template #default="{ row }">{{ formatFileSize(row.file_size) }}</template></el-table-column>
            <el-table-column v-if="!compact" prop="created_at" label="导入时间" width="175" sortable><template #default="{ row }">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column>
            <el-table-column v-if="!compact" label="问题说明" min-width="300" show-overflow-tooltip><template #default="{ row }"><span :class="{ 'error-text': row.parse_error }">{{ parseProblemText(row) }}</span></template></el-table-column>
            <el-table-column v-if="!compact" label="操作" width="300" fixed="right" align="center">
              <template #default="{ row }">
                <el-button type="primary" link @click.stop="openDetails(row)">查看</el-button>
                <el-button v-if="canParseFile(row)" type="primary" link :loading="parsingId === row.id" @click.stop="parseDirectly(row)">{{ row.import_status === 'parse_failed' ? '重试解析' : '重新解析' }}</el-button>
                <el-button v-if="canCalibrateFile(row)" link @click.stop="openCalibration(row)">校准</el-button>
                <el-button link @click.stop="showTemplateMatch(row)">模板</el-button>
                <el-button type="danger" link :loading="deletingFileId === row.id" @click.stop="confirmDeleteFile(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </section>
      </el-tab-pane>

      <el-tab-pane name="details" :disabled="!selectedFile">
        <template #label><span class="tab-label"><el-icon><View /></el-icon>文件详情</span></template>
        <section v-if="selectedFile" class="detail-workspace">
          <div class="detail-header">
            <div class="file-identity">
              <h3>{{ selectedFile.original_filename }}</h3>
              <div class="detail-meta">
                <el-tag :type="statusType(selectedFile.import_status)">{{ statusLabel(selectedFile.import_status) }}</el-tag>
                <span>{{ documentLabel(selectedFile.document_type) }}</span>
                <span>{{ selectedFile.transaction_count }} 笔有效交易</span>
                <span>SHA-256 {{ selectedFile.file_sha256.slice(0, 16) }}...</span>
              </div>
            </div>
            <div class="record-actions">
              <el-button v-if="compact ? canParseFile(selectedFile) : selectedFile.document_type === 'transaction_statement'" type="primary" :loading="parsingId === selectedFile.id" @click="parseDirectly(selectedFile)">重新自动解析</el-button>
              <el-button v-if="compact ? canCalibrateFile(selectedFile) : selectedFile.document_type === 'transaction_statement'" @click="openCalibration(selectedFile)">人工校准字段</el-button>
              <el-button v-if="compact" @click="showTemplateMatch(selectedFile)">匹配模板</el-button>
              <el-button v-if="compact" type="danger" plain :loading="deletingFileId === selectedFile.id" @click="confirmDeleteFile(selectedFile)">删除文件</el-button>
            </div>
          </div>
          <el-alert v-if="selectedFile.parse_error" :title="parseProblemText(selectedFile)" type="error" show-icon :closable="false" class="detail-error" />
          <el-tabs v-model="detailTab" class="detail-tabs">
            <el-tab-pane label="交易预览" name="transactions">
              <el-table :key="selectedFile.id" :data="transactions" stripe table-layout="auto" height="calc(100vh - 405px)" v-loading="loadingTransactions" @row-click="openEvidence">
                <el-table-column prop="transaction_date" label="交易日期" width="120" sortable />
                <el-table-column prop="source_row" label="原始行" width="100" sortable />
                <el-table-column prop="account_name" label="本方户名" min-width="150" show-overflow-tooltip />
                <el-table-column prop="account_number" label="本方账号" min-width="190" show-overflow-tooltip />
                <el-table-column prop="income_amount" label="收入" width="125" align="right" sortable />
                <el-table-column prop="expense_amount" label="支出" width="125" align="right" sortable />
                <el-table-column prop="balance" label="余额" width="125" align="right" sortable />
                <el-table-column prop="counterparty_name" label="交易对手" min-width="170" show-overflow-tooltip />
                <el-table-column prop="counterparty_account" label="对手账号" min-width="190" show-overflow-tooltip />
                <el-table-column prop="counterparty_bank" label="对方开户行" min-width="220" show-overflow-tooltip />
                <el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip />
                <el-table-column prop="verification_status" label="数据状态" width="120" />
              </el-table>
              <el-empty v-if="!transactions.length && !loadingTransactions" :description="selectedFile.document_type === 'transaction_statement' ? '尚未形成可预览的交易流水' : '该材料不是交易流水，已作为辅助资料归档'" />
            </el-tab-pane>
            <el-tab-pane label="账户归属" name="ownership">
              <div v-if="selectedOwnershipRows.length" class="ownership-batch-bar"><span>已选 {{ selectedOwnershipRows.length }} 个待核实账户</span><el-button type="primary" :loading="batchOwnershipUpdating" @click="batchConfirmOwnership">确认系统拟归属</el-button><el-button text @click="clearOwnershipSelection">取消选择</el-button></div>
              <el-table ref="ownershipTableRef" :data="ownerships" row-key="account_id" stripe height="calc(100vh - 405px)" v-loading="loadingOwnerships" @selection-change="selectedOwnershipRows = $event">
                <el-table-column type="selection" width="48" :selectable="isOwnershipSelectable" />
                <el-table-column prop="account_number" label="本方账号" min-width="190" />
                <el-table-column prop="account_name" label="流水户名" min-width="150" />
                <el-table-column prop="bank_name" label="开户行" min-width="160" />
                <el-table-column prop="owner_name" label="识别所有人" min-width="150" />
                <el-table-column prop="verification_status" label="状态" width="120"><template #default="{ row }"><el-button link :type="row.verification_status === 'verified' ? 'success' : row.verification_status === 'rejected' ? 'danger' : 'warning'" @click="openOwnerDialog(row)">{{ ownershipLabel(row.verification_status) }}</el-button></template></el-table-column>
                <el-table-column label="操作" width="110"><template #default="{ row }"><el-button type="primary" link @click="openOwnerDialog(row)">核实归属</el-button></template></el-table-column>
              </el-table>
              <el-empty v-if="!ownerships.length && !loadingOwnerships" description="解析成功后自动识别账户归属" />
            </el-tab-pane>
          </el-tabs>
        </section>
      </el-tab-pane>
      <el-tab-pane name="review">
        <template #label><span class="tab-label"><el-icon><CircleCheck /></el-icon>人工复核 <b>{{ reviewTaskCount }}</b></span></template>
        <ReviewView embedded :active="activeTab === 'review'" :project-id="projectId" />
      </el-tab-pane>
    </el-tabs>

    <AccountOwnershipDialog v-model="ownerDialogVisible" :project-id="projectId" :account="ownerTarget" @updated="ownershipUpdated" />
    <TemplateCalibrationDialog v-model="calibrationVisible" :project-id="projectId" :file="calibrationFile" @confirmed="parseWithConfirmedTemplate" />
    <el-dialog v-model="matchDialogVisible" title="模板匹配依据" width="720px">
      <el-alert v-if="templateMatch" :title="matchTitle" :type="templateMatch.action === 'auto_apply' ? 'success' : templateMatch.action === 'apply_with_review' ? 'warning' : 'info'" :closable="false" />
      <el-table v-if="templateMatch?.candidates?.length" :data="templateMatch.candidates" stripe class="match-table">
        <el-table-column prop="template_name" label="候选模板" min-width="190" />
        <el-table-column prop="bank_name" label="银行" width="150" />
        <el-table-column prop="score" label="匹配分" width="90" />
        <el-table-column label="匹配依据" min-width="260"><template #default="{ row }">表头 {{ row.basis.headers }} / 银行 {{ row.basis.bank_name }} / 位置 {{ row.basis.field_position }} / 结构 {{ row.basis.structure }}</template></el-table-column>
      </el-table>
      <el-empty v-else description="暂无可匹配模板，将使用通用识别流程" />
    </el-dialog>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="projectId" :transaction="evidenceTransaction"/>
    <FlowRequestListDrawer v-model="requestListVisible" :project-id="projectId"/>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { useCompactViewport } from '../../utils/useCompactViewport'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadFile, UploadInstance } from 'element-plus'
import { CircleCheck, ClipboardList, Files, RefreshCw as Refresh, ScanText as MagicStick, Upload as UploadFilled, Eye as View } from '@lucide/vue'
import axios from 'axios'
import {
  clearProjectDetailCache, deleteProjectFile, deleteProjectFilesBatch, fetchAnalysisState, fetchBackgroundTasks, fetchFileOwnerships, fetchProjectFiles, fetchProjects, refreshProjectAnalysis,
  fetchTransactions, matchTemplate, parseProjectFile, startBatchParse, updateAccountOwnership, uploadProjectFiles
} from '../../api/projects'
import type { Project, SourceFile, TransactionPreview } from '../../types/project'
import { formatLocalDateTime } from '../../utils/datetime'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { runBatch } from '../../utils/batch'
import TemplateCalibrationDialog from '../../components/TemplateCalibrationDialog.vue'
import ReviewView from '../review/ReviewView.vue'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import AccountOwnershipDialog from '../../components/AccountOwnershipDialog.vue'
import FlowRequestListDrawer from '../../components/FlowRequestListDrawer.vue'

const projectId = ref('')
const route=useRoute()
const projects = ref<Project[]>([])
const files = ref<SourceFile[]>([])
const selectedFiles = ref<File[]>([])
const compact = useCompactViewport()
const uploadErrors = ref<Array<{ filename: string; error: string }>>([])
const selectedFileId = ref('')
const transactions = ref<TransactionPreview[]>([])
const ownerships = ref<any[]>([])
const activeTab = ref('upload')
const detailTab = ref('transactions')
const recordFilter = ref('all')
const uploadRef = ref<UploadInstance>()
const recordTableRef = ref()
const uploading = ref(false)
const loadingFiles = ref(false)
const loadingTransactions = ref(false)
const loadingOwnerships = ref(false)
const parsingId = ref('')
const batchParsing = ref(false)
const batchTask = ref<any>(null)
const analysisState=ref<any>(null)
const retryingAnalysis=ref(false)
const analysisStateText=computed(()=>analysisState.value?.status==='running'||analysisState.value?.status==='queued'?'新流水已入库，正在自动更新风险线索、账户画像和关系分析……':analysisState.value?.status==='stale'?'项目数据已变化，系统将自动更新分析结果。':analysisState.value?.last_error_message||'自动更新未完成，上一版分析结果仍可使用。')
const deletingFileId = ref('')
const batchDeleting = ref(false)
const selectedRecordRows = ref<SourceFile[]>([])
const ownerDialogVisible = ref(false)
const ownerTarget = ref<any>(null)
const ownershipTableRef = ref()
const selectedOwnershipRows = ref<any[]>([])
const batchOwnershipUpdating = ref(false)
const calibrationVisible = ref(false)
const calibrationFile = ref<SourceFile | null>(null)
const matchDialogVisible = ref(false)
const templateMatch = ref<any>(null)
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
const requestListVisible=ref(false)
function openEvidence(row:TransactionPreview){evidenceTransaction.value=row;evidenceVisible.value=true}
let taskTimer: number | undefined
let analysisTimer: number | undefined
let analysisPollCount=0

const selectedFile = computed(() => files.value.find((file) => file.id === selectedFileId.value) || null)
const pendingStatuses = new Set(['registered', 'parse_failed', 'needs_template_calibration', 'ocr_required'])
const pendingCount = computed(() => files.value.filter((item) => pendingStatuses.has(item.import_status)).length)
const parsedCount = computed(() => files.value.filter((item) => item.import_status === 'parsed').length)
const reviewCount = computed(() => files.value.filter((item) => item.import_status === 'needs_review').length)
const reviewTaskCount = computed(() => reviewCount.value)
const materialCount = computed(() => files.value.filter((item) => item.import_status === 'reference_material').length)
const failedCount = computed(() => files.value.filter((item) => ['parse_failed', 'needs_template_calibration', 'ocr_required'].includes(item.import_status)).length)
const filteredFiles = computed(() => files.value.filter((item) => {
  if (recordFilter.value === 'all') return true
  if (recordFilter.value === 'pending') return pendingStatuses.has(item.import_status)
  if (recordFilter.value === 'parsed') return item.import_status === 'parsed'
  if (recordFilter.value === 'review') return item.import_status === 'needs_review'
  if (recordFilter.value === 'material') return item.import_status === 'reference_material'
  return ['parse_failed', 'needs_template_calibration', 'ocr_required'].includes(item.import_status)
}))
const selectedParsableRows = computed(() => selectedRecordRows.value.filter(canParseFile))
const selectedPendingParseRows = computed(() => selectedParsableRows.value.filter((item) => pendingStatuses.has(item.import_status)))
const selectedReparseRows = computed(() => selectedParsableRows.value.filter((item) => !pendingStatuses.has(item.import_status)))
const matchTitle = computed(() => {
  if (!templateMatch.value?.best_match) return '未匹配到已知模板，将使用通用识别'
  const actions: Record<string, string> = { auto_apply: '匹配把握高，将自动采用', apply_with_review: '匹配把握一般，将重点校验', generic_recognition: '匹配不足，将使用通用识别' }
  return `${actions[templateMatch.value.action]}（最高 ${templateMatch.value.best_match.score} 分）`
})

function handleChange(uploadFile: UploadFile) { if (uploadFile.raw && !selectedFiles.value.some((item) => item.name === uploadFile.raw?.name && item.size === uploadFile.raw?.size)) selectedFiles.value.push(uploadFile.raw) }
function handleRemove(uploadFile: UploadFile) { selectedFiles.value = selectedFiles.value.filter((item) => item.name !== uploadFile.name || item.size !== uploadFile.size) }

async function upload() {
  uploading.value = true
  uploadErrors.value = []
  try {
    const result = await uploadProjectFiles(projectId.value, selectedFiles.value)
    uploadErrors.value = result.errors
    const newIds = result.files.filter((item) => !item.duplicate).map((item) => item.id)
    const archiveText = result.archive_count ? `，已解开 ${result.archive_count} 个压缩包` : ''
    const skippedText = result.skipped_count ? `，跳过 ${result.skipped_count} 份非支持文件` : ''
    const registeredCount = newIds.length
    const summary = `新登记 ${registeredCount} 份${archiveText}，重复 ${result.duplicate_count} 份${skippedText}`
    if (!result.success_count) {
      ElMessage.warning(summary)
      return
    }
    selectedFiles.value = []
    uploadRef.value?.clearFiles()
    activeTab.value = 'records'
    await loadFiles(false)
    if (newIds.length) await beginBatchParse(newIds)
    ElMessage.success(newIds.length ? `${summary}；已提交后台识别` : summary)
  } catch (error) { showError(error, '导入失败') }
  finally { uploading.value = false }
}

async function beginBatchParse(ids?: string[]) {
  const result = await startBatchParse(projectId.value, ids)
  batchParsing.value = true
  batchTask.value = { id: result.task_id, status: 'running', progress: 0, message: '正在准备批量识别银行流水' }
  pollTask(result.task_id)
}
async function startPendingParse() { try { activeTab.value = 'records'; await beginBatchParse() } catch (error) { showError(error, '无法启动批量识别') } }
async function batchParseSelected() {
  if (!selectedPendingParseRows.value.length) return ElMessage.warning('所选文件中没有待处理或需要重试的银行流水')
  try {
    await beginBatchParse(selectedPendingParseRows.value.map((item) => item.id))
    clearRecordSelection()
  } catch (error) {
    showError(error, '无法启动所选文件的批量识别')
  }
}
async function batchReparseSelected() {
  const targets = [...selectedReparseRows.value]
  if (!targets.length) return
  try {
    await ElMessageBox.confirm(`确定重新识别所选 ${targets.length} 份已处理文件吗？现有标准化结果会重新生成，项目分析将在全部完成后统一更新。`, '批量重新识别', { type: 'warning', confirmButtonText: '开始重新识别', cancelButtonText: '取消' })
  } catch { return }
  try {
    await beginBatchParse(targets.map((item) => item.id))
    clearRecordSelection()
  } catch (error) {
    showError(error, '无法启动批量重新识别')
  }
}
async function pollTask(taskId: string) {
  window.clearTimeout(taskTimer)
  try {
    const tasks = await fetchBackgroundTasks(projectId.value)
    const task = tasks.find((item) => item.id === taskId)
    if (task) batchTask.value = task
    if (task && task.status !== 'running') clearProjectDetailCache(projectId.value)
    await refreshFilesOnly()
    if (task?.status === 'running') taskTimer = window.setTimeout(() => pollTask(taskId), 1500)
    else {
      batchParsing.value = false
      const detail = parseDetail(task?.detail_json)
      if (task?.status === 'completed') {const synced=Number(detail.flow_request_updated||0);const dedupe=Number(detail.cross_file_duplicate_count||0);ElMessage.success(`识别完成：入库 ${Number(detail.parsed_files || 0) + Number(detail.review_files || 0)} 份，共识别 ${detail.transaction_count || 0} 笔交易${dedupe?`，其中 ${dedupe} 笔跨文件重复记录未重复统计`:''}${synced?`，${synced} 个待调取账户已自动标记为已调取并导入项目`:''}，分析结果已同步更新`)}
    }
  } catch { taskTimer = window.setTimeout(() => pollTask(taskId), 2500) }
}

async function loadFiles(loadDetail = true) {
  if (!projectId.value) return
  rememberProjectId(projectId.value)
  loadingFiles.value = true
  try {
    await refreshFilesOnly()
    if (loadDetail && selectedFileId.value) await Promise.all([loadTransactions(), loadOwnerships()])
  } catch (error) { showError(error, '加载导入记录失败') }
  finally { loadingFiles.value = false }
}
async function refreshFilesOnly() {
  files.value = await fetchProjectFiles(projectId.value)
  analysisState.value=await fetchAnalysisState(projectId.value)
  scheduleAnalysisPoll()
  if (selectedFileId.value && !files.value.some((item) => item.id === selectedFileId.value)) selectedFileId.value = ''
}

function scheduleAnalysisPoll(){
  window.clearTimeout(analysisTimer)
  if(!['stale','queued','running'].includes(analysisState.value?.status)||analysisPollCount>=40){analysisPollCount=0;return}
  analysisTimer=window.setTimeout(pollAnalysisState,1500)
}
async function pollAnalysisState(){
  try{analysisState.value=await fetchAnalysisState(projectId.value);analysisPollCount+=1;scheduleAnalysisPoll()}
  catch{analysisTimer=window.setTimeout(pollAnalysisState,2500)}
}

async function retryAnalysis(){
  retryingAnalysis.value=true
  try{
    analysisState.value=await refreshProjectAnalysis(projectId.value)
    ElMessage.info('已重新开始更新分析，上一版结果会保留到新结果生成完成')
    analysisPollCount=0;scheduleAnalysisPoll()
  }catch(error){showError(error,'无法重新更新分析')}
  finally{retryingAnalysis.value=false}
}

async function selectFile(row: SourceFile) { selectedFileId.value = row.id; activeTab.value = 'details'; detailTab.value = 'transactions'; await Promise.all([loadTransactions(), loadOwnerships()]) }
async function openDetails(row: SourceFile) { await selectFile(row) }
async function loadTransactions() {
  if (!selectedFileId.value) return void (transactions.value = [])
  loadingTransactions.value = true
  try { transactions.value = await fetchTransactions(projectId.value, selectedFileId.value) }
  catch (error) { transactions.value = []; showError(error, '加载交易预览失败') }
  finally { loadingTransactions.value = false }
}
async function loadOwnerships() {
  if (!selectedFileId.value) return void (ownerships.value = [])
  loadingOwnerships.value = true
  try { ownerships.value = await fetchFileOwnerships(projectId.value, selectedFileId.value) }
  catch { ownerships.value = [] }
  finally { loadingOwnerships.value = false }
}

async function parseDirectly(file: SourceFile) {
  parsingId.value = file.id
  try {
    const result = await parseProjectFile(projectId.value, file.id)
    const synced=result.flow_request_sync?.updated_count||0
    const dedupe=result.cross_file_duplicate_count?`；其中 ${result.cross_file_duplicate_count} 笔已在其他材料出现，仅保留为原始证据、不重复统计`:''
    ElMessage.success(result.import_status === 'reference_material' ? '已识别为辅助资料并归档' : `已识别 ${result.transaction_count} 笔，仅生成 ${result.review_count} 项复核问题${dedupe}${synced?`；${synced} 个待调取账户已自动办结`:''}`)
    selectedFileId.value = file.id
    await loadFiles()
  } catch (error) { showError(error, '解析失败，原因已记录') }
  finally { parsingId.value = '' }
}
function openCalibration(file: SourceFile) { calibrationFile.value = file; calibrationVisible.value = true }
async function parseWithConfirmedTemplate(payload: { templateId: string }) {
  const file = calibrationFile.value
  if (!file) return
  parsingId.value = file.id
  try { const result = await parseProjectFile(projectId.value, file.id, payload.templateId); const synced=result.flow_request_sync?.updated_count||0;const dedupe=result.cross_file_duplicate_count?`，其中 ${result.cross_file_duplicate_count} 笔为跨文件重复证据、未重复统计`:'';ElMessage.success(`已按确认模板识别 ${result.transaction_count} 笔${dedupe}${synced?`，${synced} 个待调取账户已自动办结`:''}`); await loadFiles() }
  catch (error) { showError(error, '按模板解析失败') }
  finally { parsingId.value = '' }
}
async function showTemplateMatch(row: SourceFile) { try { templateMatch.value = await matchTemplate(projectId.value, row.id); matchDialogVisible.value = true } catch (error) { showError(error, '模板匹配失败') } }

function handleFileAction(command: string, row: SourceFile) {
  if (command === 'parse') return parseDirectly(row)
  if (command === 'calibrate') return openCalibration(row)
  if (command === 'template') return showTemplateMatch(row)
  if (command === 'delete') return confirmDeleteFile(row)
}

function canParseFile(row: SourceFile) { return ['xls', 'xlsx', 'csv', 'pdf', 'jpg', 'png'].includes(row.file_type) && row.import_status !== 'parsing' }
function canCalibrateFile(row: SourceFile) { return ['xls', 'xlsx', 'pdf', 'jpg', 'png'].includes(row.file_type) && !['reference_material', 'archive_extracted'].includes(row.import_status) }
function isRecordSelectable(row: SourceFile) { return row.import_status !== 'parsing' }
function handleRecordSelection(rows: SourceFile[]) { selectedRecordRows.value = rows }
function clearRecordSelection() { recordTableRef.value?.clearSelection(); selectedRecordRows.value = [] }

async function batchDeleteSelected() {
  const targets = [...selectedRecordRows.value]
  if (!targets.length) return
  try {
    await ElMessageBox.confirm(
      `确定删除所选 ${targets.length} 份文件的导入结果吗？相关交易和分析结果会重新计算，原始只读文件与审计日志仍会保留。`,
      '批量删除导入记录',
      { type: 'warning', confirmButtonText: `删除 ${targets.length} 份`, cancelButtonText: '取消' }
    )
  } catch { return }

  batchDeleting.value = true
  try {
    const result = await deleteProjectFilesBatch(projectId.value, targets.map((file) => file.id))
    if (result.deleted.includes(selectedFileId.value)) {
      selectedFileId.value = ''
      activeTab.value = 'records'
    }
    clearRecordSelection()
    await loadFiles(false)
    if (result.failed_count) ElMessage.warning(`已删除 ${result.deleted_count} 份，${result.failed_count} 份未能删除，请查看保留的记录后重试`)
    else ElMessage.success(`已删除 ${result.deleted_count} 份导入结果，项目分析只重新计算一次`)
  } finally {
    batchDeleting.value = false
  }
}

async function confirmDeleteFile(file: SourceFile) {
  try { await ElMessageBox.confirm(`确定删除“${file.original_filename}”的导入结果吗？原始只读文件和审计日志仍会保留。`, '删除导入记录', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }) } catch { return }
  deletingFileId.value = file.id
  try { await deleteProjectFile(projectId.value, file.id); if (selectedFileId.value === file.id) { selectedFileId.value = ''; activeTab.value = 'records' }; await loadFiles(false); ElMessage.success('导入结果已删除') }
  catch (error) { showError(error, '删除失败') }
  finally { deletingFileId.value = '' }
}
function openOwnerDialog(row: any) { ownerTarget.value = row; ownerDialogVisible.value = true }
function ownershipLabel(status:string){return status==='verified'?'已确认':status==='rejected'?'已排除':status==='unresolved'?'待识别':'待核实'}
function isOwnershipSelectable(row:any){return row.verification_status!=='verified'&&!!row.account_id&&!!row.owner_entity_id}
function clearOwnershipSelection(){ownershipTableRef.value?.clearSelection();selectedOwnershipRows.value=[]}
async function batchConfirmOwnership(){
  const targets=selectedOwnershipRows.value.filter(isOwnershipSelectable)
  if(!targets.length)return ElMessage.warning('所选账户没有可直接确认的拟归属对象')
  try{await ElMessageBox.confirm(`确定按系统当前拟归属，批量确认这 ${targets.length} 个账户吗？请仅在户名和归属对象确实一致时使用。`,'批量确认账户归属',{type:'warning',confirmButtonText:'确认归属',cancelButtonText:'取消'})}catch{return}
  batchOwnershipUpdating.value=true
  try{
    const result=await runBatch(targets,row=>updateAccountOwnership(projectId.value,row.account_id,{decision:'confirm',owner_entity_type:row.owner_entity_type,owner_entity_id:row.owner_entity_id,verification_status:'verified'}),4)
    clearOwnershipSelection();await loadOwnerships()
    if(result.failed.length)ElMessage.warning(`已确认 ${result.succeeded.length} 个，${result.failed.length} 个失败，请逐个核对`)
    else ElMessage.success(`已批量确认 ${result.succeeded.length} 个账户归属`)
  }finally{batchOwnershipUpdating.value=false}
}
async function ownershipUpdated(){clearOwnershipSelection();await loadOwnerships()}

function documentLabel(value: string) { return ({ transaction_statement: '交易流水', account_information: '账户资料', wealth_material: '理财资料', credit_report: '征信资料', unknown: '待识别材料' } as Record<string, string>)[value] || '其他材料' }
function statusLabel(value: string) { return ({ registered: '待识别', parsing: '识别中', parsed: '已入库', needs_review: '少量待复核', reference_material: '资料已归档', archive_extracted: '压缩包已解开', archive_failed: '压缩包失败', parse_failed: '解析失败', needs_template_calibration: '需要校准', ocr_required: '需要OCR', unsupported: '暂不支持' } as Record<string, string>)[value] || value }
function statusType(value: string): 'success' | 'warning' | 'danger' | 'info' | 'primary' { if (value === 'parsed') return 'success'; if (value === 'needs_review') return 'warning'; if (['parse_failed', 'unsupported'].includes(value)) return 'danger'; if (value === 'parsing') return 'primary'; return 'info' }
function statusHint(row: SourceFile) { if (row.import_status === 'reference_material') return '非交易流水，不进入交易分析'; if (row.import_status === 'archive_extracted') return '原压缩包已只读归档，包内材料已分别登记'; if (row.import_status === 'parsed') return row.applied_template_id ? '已使用模板解析' : '已通过通用规则解析'; if (row.import_status === 'registered') return '等待自动识别'; return '' }
function parseProblemText(row: SourceFile) {
  const message = String(row.parse_error || '')
  if (!message) return statusHint(row)
  if (message.includes('openpyxl does not support the old .xls')) return '这是旧版 XLS 工作簿，系统将使用兼容读取器重新解析。'
  if (message.includes('File is not a zip file')) return '文件名虽为 XLSX，但内容不是标准 XLSX，可能被改名、损坏或设置了打开密码；请解除保护并另存为 XLSX。'
  if (message.includes('没有一行能够转换为标准流水')) return '已经找到交易表，但日期、金额或借贷方向未能可靠转换；可先重试解析，仍失败时再校准字段。'
  return message
}
function formatFileSize(value: number) { if (value < 1024) return `${value} B`; if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`; return `${(value / 1024 / 1024).toFixed(1)} MB` }
function parseDetail(value: string | undefined) { try { return JSON.parse(value || '{}') } catch { return {} } }
function showError(error: unknown, fallback: string) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || fallback : fallback) }
async function loadProjects() { projects.value = await fetchProjects(); if (projects.value.length) { projectId.value = resolveProjectId(projects.value, route.query.project_id); await loadFiles(false) } }

onMounted(async()=>{if(route.query.tab==='review')activeTab.value='review';await loadProjects()})
onBeforeUnmount(() => {window.clearTimeout(taskTimer);window.clearTimeout(analysisTimer)})
</script>

<style scoped>
.import-page { min-height: 100%; }
.page-header { align-items: center; padding: 0 0 16px; }
h3 { margin: 0; color: var(--app-text); }
.page-header p { margin: 5px 0 0; }
.header-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.project-select { width: 300px; }
.task-alert { margin-top: 12px; }
.analysis-state-alert{display:flex;align-items:center;gap:10px;margin-top:12px}.analysis-state-alert .el-alert{flex:1}.analysis-state-alert .el-button{flex:0 0 auto}
.task-progress { width: 320px; margin-top: 8px; }
.workspace-tabs { margin-top: 8px; }
.workspace-tabs :deep(.el-tabs__header) { margin: 0; }
.workspace-tabs :deep(.el-tabs__nav-wrap::after) { height: 1px; background: var(--app-border); }
.workspace-tabs :deep(.el-tabs__item) { height: 43px; padding: 0 18px; }
.workspace-tabs :deep(.el-tabs__item.is-active) { font-weight: 650; }
.workspace-tabs :deep(.el-tabs__content) { overflow: visible; }
.tab-label { display: inline-flex; align-items: center; gap: 6px; }
.tab-label b { min-width: 24px; padding: 1px 7px; border-radius: 10px; background: var(--app-accent-soft); color: var(--app-accent); font-size: 12px; text-align: center; }
.upload-workspace { max-width: 1040px; margin: 16px auto 0; padding: 24px; border: 1px solid var(--app-border); border-radius: var(--app-radius); background: var(--app-surface); box-shadow: var(--app-shadow); }
.upload-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; margin-bottom: 18px; }
.upload-heading h3 { font-size: 20px; font-weight: 650; }
.upload-heading p { margin: 7px 0 0; color: var(--app-muted); font-size: 13px; }
.format-list { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; }
.format-list span { padding: 4px 8px; border: 1px solid var(--app-border); border-radius: 5px; background: var(--app-surface); color: var(--app-muted); font-size: 11px; line-height: 1.4; }
.upload-zone { min-width: 0; }
.upload-zone :deep(.el-upload) { display: block; }
.upload-zone :deep(.el-upload-dragger) { width: 100%; min-height: 200px; display: flex; flex-direction: column; align-items: center; justify-content: center; border: 1px dashed var(--el-border-color-hover); background: var(--app-canvas); border-radius: 8px; transition: border-color .18s ease, background .18s ease; }
.upload-zone :deep(.el-upload-dragger:hover) { border-color: var(--app-accent); background: var(--app-accent-soft); }
.upload-zone :deep(.el-upload-list) { margin: 10px 0 0; padding: 0 4px; max-height: 154px; overflow: auto; }
.upload-zone :deep(.el-upload-list__item) { height: 32px; margin-top: 2px; border-radius: 2px; }
.upload-icon { width: 48px; height: 48px; border-radius: 50%; background: var(--app-accent-soft); font-size: 24px; color: var(--app-accent); margin-bottom: 12px; }
.upload-title { color: var(--app-text); font-size: 17px; font-weight: 600; }
.upload-subtitle { margin-top: 7px; color: var(--app-muted); font-size: 13px; }
.upload-actions { display: flex; align-items: center; justify-content: space-between; gap: 18px; padding-top: 16px; }
.selection-status { display: flex; align-items: baseline; gap: 6px; color: light-dark(#607089, var(--app-muted)); font-size: 13px; }
.selection-count { color: var(--app-accent); font-size: 21px; font-weight: 650; }
.security-note { margin-left: 12px; padding-left: 16px; border-left: 1px solid light-dark(#d7e0eb, var(--app-border)); color: light-dark(#8491a3, var(--app-muted)); }
.records-workspace { padding-top: 14px; }
.record-toolbar { display: flex; align-items: center; justify-content: space-between; margin: 0 0 12px; }
.record-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
.batch-selection { color: light-dark(#315f8e, var(--app-link)); font-size: 13px; font-weight: 600; }
.batch-hint { margin: -2px 0 10px; }
.record-toolbar :deep(.el-radio-button__inner) { min-width: 92px; box-shadow: none; }
.record-toolbar :deep(.el-radio-button.is-active .el-radio-button__inner) { color: var(--app-on-accent); }
.record-toolbar :deep(.el-radio-button:first-child .el-radio-button__inner) { border-radius: 4px 0 0 4px; }
.record-toolbar :deep(.el-radio-button:last-child .el-radio-button__inner) { border-radius: 0 4px 4px 0; }
.records-workspace :deep(.el-table td.el-table__cell) { height: 44px; }
.more-action { margin-left: 8px; color: light-dark(#63758d, var(--app-muted)); }
.more-action .el-icon { margin-left: 3px; }
.error-text { color: light-dark(#c2413b, var(--app-negative)); }
.detail-workspace { padding-top: 14px; }
.detail-header { display: flex; justify-content: space-between; gap: 20px; align-items: center; padding: 0 0 14px; }
.file-identity { min-width: 0; }
.file-identity h3 { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.detail-meta { display: flex; align-items: center; gap: 14px; margin-top: 9px; color: light-dark(#6d7b90, var(--app-muted)); font-size: 13px; }
.detail-error { margin-bottom: 8px; }
.detail-tabs :deep(.el-tabs__header) { margin-bottom: 10px; }
.ownership-batch-bar{display:flex;align-items:center;justify-content:flex-end;gap:8px;padding:0 0 10px}.ownership-batch-bar span{margin-right:auto;color:light-dark(#315f8e, var(--app-link));font-size:13px;font-weight:600}
@media (max-width: 900px) {
  .page-header, .header-actions { align-items: stretch; flex-direction: column; }
  .project-select { width: 100%; }
  .upload-workspace { padding: 14px; }
  .upload-heading, .upload-actions { align-items: stretch; flex-direction: column; }
  .format-list { justify-content: flex-start; }
  .security-note { display: none; }
  .record-toolbar { align-items: flex-start; gap: 10px; flex-direction: column; }
}
@media(max-width:760px){.task-progress{width:100%}.record-actions,.detail-meta,.ownership-batch-bar{flex-wrap:wrap}.detail-header,.analysis-state-alert{align-items:stretch;flex-direction:column}.upload-title,.upload-subtitle{text-align:center}.header-actions{justify-content:flex-start}.project-select{min-width:0}.record-toolbar :deep(.el-radio-group){display:flex;flex-wrap:wrap;gap:4px}.record-toolbar :deep(.el-radio-button__inner){border:1px solid light-dark(#d9e1dd, var(--app-border));border-radius:4px!important}.page-header h2{font-size:20px}}
.record-file { display: grid; gap: 4px; min-height: 44px; width: 100%; padding: 5px 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
.record-file span { color: light-dark(#566760, var(--app-muted)); font-size: 12px; }
@media (max-width: 800px) {
  .detail-header .record-actions { justify-content: flex-start; }
  .file-identity { min-width: 0; overflow-wrap: anywhere; }
  .file-identity h3 { white-space: normal; }
}
</style>

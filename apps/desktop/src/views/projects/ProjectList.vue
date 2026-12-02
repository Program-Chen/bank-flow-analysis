<template>
  <div class="section project-page">
    <header class="page-header">
      <div>
        <h2>{{ pageTitle('/projects') }}</h2>
      </div>
      <div class="page-actions">
        <el-button :icon="RefreshCw" aria-label="刷新项目" title="刷新项目" :loading="loading" @click="load" />
        <el-button type="primary" :icon="Plus" @click="openCreate">新建项目</el-button>
      </div>
    </header>

    <div class="project-overview">
      <div><span class="metric-label"><FolderOpen aria-hidden="true" />在办项目</span><strong>{{ activeProjectCount }}</strong><small>共 {{ projects.length }} 个项目</small></div>
      <div><span class="metric-label"><FileText aria-hidden="true" />原始材料</span><strong>{{ totalFiles.toLocaleString('zh-CN') }}</strong><small>全部项目已登记文件</small></div>
      <div><span class="metric-label"><ReceiptText aria-hidden="true" />有效流水</span><strong>{{ totalTransactions.toLocaleString('zh-CN') }}</strong><small>已完成标准化入库</small></div>
      <div><span class="metric-label"><ClipboardCheck aria-hidden="true" />待处理事项</span><strong class="attention">{{ totalPending.toLocaleString('zh-CN') }}</strong><small>人工复核与风险线索</small></div>
    </div>

    <div class="project-toolbar">
      <el-input v-model="keyword" clearable placeholder="搜索项目名称、编号或备注" class="project-search">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <el-segmented v-model="statusFilter" :options="statusOptions" />
      <span class="result-count">显示 {{ filteredProjects.length }} 个项目</span>
    </div>

    <div v-if="projects.length" class="project-workspace">
      <ul v-if="compact" class="project-picker" aria-label="项目列表">
        <li v-for="project in filteredProjects" :key="project.id">
          <button type="button" :aria-pressed="selectedProject?.id === project.id" @click="selectProject(project)">
            <strong>{{ project.project_name }}</strong>
            <span>{{ project.project_code }} · {{ number(project.transaction_count) }} 笔流水</span>
          </button>
        </li>
      </ul>
      <div v-else class="project-list-panel">
        <el-table
          :data="filteredProjects"
          row-key="id"
          highlight-current-row
          :current-row-key="selectedProject?.id"
          max-height="min(55dvh, 560px)"
          v-loading="loading"
          @row-click="selectProject"
        >
          <el-table-column prop="project_name" label="项目" min-width="218" fixed>
            <template #default="{ row }">
              <div class="project-name-cell"><strong>{{ row.project_name }}</strong><span>{{ row.project_code }}</span></div>
            </template>
          </el-table-column>
          <el-table-column prop="transaction_count" label="数据规模" min-width="132">
            <template #default="{ row }">
              <div class="data-size-cell"><strong>{{ number(row.transaction_count) }} 笔</strong><span>{{ number(row.source_file_count) }} 份材料</span></div>
            </template>
          </el-table-column>
          <el-table-column prop="pending_review_count" label="待处理" min-width="115">
            <template #default="{ row }">
              <div class="pending-cell"><span v-if="row.pending_review_count" class="pending-warning">复核 {{ number(row.pending_review_count) }}</span><span v-if="row.risk_clue_count">线索 {{ number(row.risk_clue_count) }}</span><span v-if="!row.pending_review_count && !row.risk_clue_count" class="muted">暂无</span></div>
            </template>
          </el-table-column>
          <el-table-column prop="last_activity_at" label="最近活动" width="165"><template #default="{ row }">{{ formatLocalDateTime(row.last_activity_at || row.updated_at) }}</template></el-table-column>
          <el-table-column label="操作" width="118" fixed="right">
            <template #default="{ row }"><el-button type="primary" link @click.stop="selectProject(row)">查看</el-button><el-button link @click.stop="openEdit(row)">编辑</el-button></template>
          </el-table-column>
        </el-table>
      </div>

      <aside v-if="selectedProject" ref="projectDetails" class="project-detail-panel" tabindex="-1">
        <div class="detail-heading">
          <div><span class="project-code">{{ selectedProject.project_code }}</span><h3>{{ selectedProject.project_name }}</h3></div>
          <el-tag :type="selectedProject.status === 'active' ? 'success' : 'info'">{{ statusLabel(selectedProject.status) }}</el-tag>
        </div>
        <p class="project-description">{{ selectedProject.description || '尚未填写项目说明。' }}</p>

        <dl class="project-meta">
          <div><dt>调查时间</dt><dd>{{ investigationRange(selectedProject) }}</dd></div>
          <div><dt>创建时间</dt><dd>{{ formatLocalDateTime(selectedProject.created_at) }}</dd></div>
          <div><dt>最近活动</dt><dd>{{ formatLocalDateTime(selectedProject.last_activity_at || selectedProject.updated_at) }}</dd></div>
        </dl>

        <div class="detail-metrics">
          <div><span>原始材料</span><strong>{{ number(selectedProject.source_file_count) }}</strong></div>
          <div><span>有效流水</span><strong>{{ number(selectedProject.transaction_count) }}</strong></div>
          <div><span>待复核</span><strong>{{ number(selectedProject.pending_review_count) }}</strong></div>
          <div><span>风险线索</span><strong>{{ number(selectedProject.risk_clue_count) }}</strong></div>
        </div>

        <div class="quick-title">进入项目</div>
        <div class="quick-actions">
          <el-button :icon="Upload" @click="openWorkspace('/imports')">材料导入</el-button>
          <el-button :icon="ReceiptText" @click="openWorkspace('/transactions')">流水明细</el-button>
          <el-button :icon="ChartNoAxesCombined" @click="openWorkspace('/statistics')">统计分析</el-button>
          <el-button :icon="UsersRound" @click="openWorkspace('/accounts')">人员与机构</el-button>
        </div>

        <div class="detail-actions">
          <el-button :icon="Pencil" @click="openEdit(selectedProject)">编辑项目信息</el-button>
          <el-button type="danger" plain :icon="Trash2" :loading="deletingId === selectedProject.id" @click="confirmDelete(selectedProject)">删除项目</el-button>
        </div>
      </aside>
    </div>

    <el-empty v-else-if="!loading" description="尚未创建项目">
      <el-button type="primary" @click="openCreate">创建第一个项目</el-button>
    </el-empty>

    <el-dialog v-model="dialogVisible" :title="dialogMode === 'create' ? '新建项目' : '编辑项目'" width="620px" destroy-on-close @closed="resetForm">
      <el-form :model="form" label-position="top" class="project-form">
        <div class="form-grid">
          <el-form-item label="项目名称" required><el-input v-model="form.project_name" maxlength="120" show-word-limit placeholder="输入案件或审计项目名称" /></el-form-item>
          <el-form-item label="项目编号" required><el-input v-model="form.project_code" :disabled="dialogMode === 'edit'" maxlength="80" placeholder="例如：2026-001" /></el-form-item>
          <el-form-item label="调查开始"><el-date-picker v-model="form.investigation_start_date" value-format="YYYY-MM-DD" clearable placeholder="开始日期" /></el-form-item>
          <el-form-item label="调查结束"><el-date-picker v-model="form.investigation_end_date" value-format="YYYY-MM-DD" clearable placeholder="结束日期" /></el-form-item>
        </div>
        <el-form-item label="项目说明"><el-input v-model="form.description" type="textarea" :rows="4" maxlength="1000" show-word-limit placeholder="记录调查范围、涉及对象或工作目标" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialogVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="submit">{{ dialogMode === 'create' ? '创建项目' : '保存修改' }}</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ChartNoAxesCombined, ClipboardCheck, FileText, FolderOpen, Pencil, Plus,
  ReceiptText, RefreshCw, Search, Trash2, Upload, UsersRound,
} from '@lucide/vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import { createProject, deleteProject, fetchProjects, updateProject } from '../../api/projects'
import type { Project } from '../../types/project'
import { formatLocalDateTime } from '../../utils/datetime'
import { useCompactViewport } from '../../utils/useCompactViewport'

const router = useRouter()
const compact = useCompactViewport()
const projectDetails = ref<HTMLElement>()
const projects = ref<Project[]>([])
const selectedProjectId = ref('')
const loading = ref(false)
const saving = ref(false)
const deletingId = ref('')
const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const editingId = ref('')
const keyword = ref('')
const statusFilter = ref('active')
const statusOptions = [{ label: '在办项目', value: 'active' }, { label: '全部项目', value: 'all' }]
const form = reactive({ project_name: '', project_code: '', description: '', investigation_start_date: '', investigation_end_date: '' })

const filteredProjects = computed(() => projects.value.filter((item) => {
  if (statusFilter.value === 'active' && item.status !== 'active') return false
  const key = keyword.value.trim().toLowerCase()
  return !key || [item.project_name, item.project_code, item.description].some((value) => String(value || '').toLowerCase().includes(key))
}))
const selectedProject = computed(() => projects.value.find((item) => item.id === selectedProjectId.value) || filteredProjects.value[0] || null)
const activeProjectCount = computed(() => projects.value.filter((item) => item.status === 'active').length)
const totalFiles = computed(() => projects.value.reduce((sum, item) => sum + Number(item.source_file_count || 0), 0))
const totalTransactions = computed(() => projects.value.reduce((sum, item) => sum + Number(item.transaction_count || 0), 0))
const totalPending = computed(() => projects.value.reduce((sum, item) => sum + Number(item.pending_review_count || 0) + Number(item.risk_clue_count || 0), 0))

async function load() {
  loading.value = true
  try {
    projects.value = await fetchProjects()
    if (!projects.value.some((item) => item.id === selectedProjectId.value)) selectedProjectId.value = projects.value[0]?.id || ''
  } catch { ElMessage.error('项目列表加载失败，请检查本地后端服务') }
  finally { loading.value = false }
}

async function selectProject(project: Project) {
  selectedProjectId.value = project.id
  if (compact.value) {
    await nextTick()
    projectDetails.value?.focus({ preventScroll: true })
    projectDetails.value?.scrollIntoView({ block: 'start' })
  }
}
function openCreate() { dialogMode.value = 'create'; resetForm(); dialogVisible.value = true }
function openEdit(project: Project) {
  dialogMode.value = 'edit'; editingId.value = project.id
  Object.assign(form, { project_name: project.project_name, project_code: project.project_code, description: project.description || '', investigation_start_date: project.investigation_start_date || '', investigation_end_date: project.investigation_end_date || '' })
  dialogVisible.value = true
}

async function submit() {
  if (!form.project_name.trim() || !form.project_code.trim()) { ElMessage.warning('请填写项目名称和项目编号'); return }
  if (form.investigation_start_date && form.investigation_end_date && form.investigation_start_date > form.investigation_end_date) { ElMessage.warning('调查结束日期不能早于开始日期'); return }
  saving.value = true
  try {
    if (dialogMode.value === 'create') {
      const project = await createProject({ ...form, description: form.description || undefined, investigation_start_date: form.investigation_start_date || undefined, investigation_end_date: form.investigation_end_date || undefined })
      selectedProjectId.value = project.id
      ElMessage.success('项目已创建')
    } else {
      await updateProject(editingId.value, { project_name: form.project_name.trim(), description: form.description || '', investigation_start_date: form.investigation_start_date || '', investigation_end_date: form.investigation_end_date || '' })
      ElMessage.success('项目信息已更新')
    }
    dialogVisible.value = false
    await load()
  } catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '保存失败' : '保存失败') }
  finally { saving.value = false }
}

async function confirmDelete(project: Project) {
  try { await ElMessageBox.confirm(`确定删除项目“${project.project_name}”吗？项目将从列表隐藏，原始材料和操作日志继续保留。`, '删除项目', { confirmButtonText: '删除项目', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' }) }
  catch { return }
  deletingId.value = project.id
  try { await deleteProject(project.id); ElMessage.success('项目已删除'); await load() }
  catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '删除失败' : '删除失败') }
  finally { deletingId.value = '' }
}

function openWorkspace(path: string) {
  if (!selectedProject.value) return
  localStorage.setItem('active_project_id', selectedProject.value.id)
  router.push({ path, query: { project_id: selectedProject.value.id } })
}
function resetForm() { editingId.value = ''; Object.assign(form, { project_name: '', project_code: '', description: '', investigation_start_date: '', investigation_end_date: '' }) }
function number(value?: number) { return Number(value || 0).toLocaleString('zh-CN') }
function statusLabel(status: string) { return ({ active: '在办', archived: '已归档', completed: '已完成' } as Record<string, string>)[status] || status }
function investigationRange(project: Project) { return project.investigation_start_date || project.investigation_end_date ? `${project.investigation_start_date || '未设置'} 至 ${project.investigation_end_date || '未设置'}` : '未设置' }

onMounted(load)
</script>

<style scoped>
.project-page .page-header { align-items: center; margin-bottom: 18px; border: 0; padding: 0; }
.project-overview { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.project-overview > div, .project-list-panel, .project-detail-panel {
  min-width: 0;
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}
.project-overview > div { padding: 17px 18px; }
.project-overview span, .project-overview small { display: block; color: var(--app-muted); }
.project-overview .metric-label { display: flex; align-items: center; gap: 8px; }
.metric-label .lucide { box-sizing: content-box; width: 16px; height: 16px; padding: 6px; border-radius: 50%; background: var(--app-accent-soft); color: var(--app-accent); }
.project-overview span { font-size: 13px; font-weight: 550; }
.project-overview strong {
  display: block;
  margin: 7px 0;
  font-size: clamp(21px, 2.9vw, 32px);
  font-weight: 650;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
  letter-spacing: -.035em;
  overflow-wrap: anywhere;
}
.project-overview strong.attention, .pending-warning { color: var(--app-warning); }
.project-overview small { font-size: 12px; line-height: 1.5; }
.project-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin: 20px 0 11px; }
.project-search { width: min(320px, 100%); }
.result-count { margin-left: auto; color: var(--app-muted); font-size: 12px; }
.project-workspace { display: grid; grid-template-columns: minmax(0, 1fr) minmax(295px, 330px); gap: 16px; align-items: start; }
.project-list-panel { overflow: hidden; }
.project-list-panel :deep(.el-table__inner-wrapper::before) { display: none; }
.project-list-panel :deep(.el-table__row) { cursor: pointer; }
.project-detail-panel { padding: 18px; }
.project-name-cell strong, .project-name-cell span, .data-size-cell strong, .data-size-cell span { display: block; }
.project-name-cell strong { font-size: 14px; }
.project-name-cell span, .data-size-cell span { margin-top: 4px; color: var(--app-muted); font-size: 12px; }
.pending-cell { display: flex; flex-wrap: wrap; gap: 5px 10px; font-size: 12px; }
.detail-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.detail-heading h3 { margin: 5px 0 0; font-size: 18px; line-height: 1.4; }
.project-code { color: var(--app-accent); font-size: 12px; font-weight: 600; }
.project-description { margin: 12px 0 16px; color: var(--app-muted); line-height: 1.55; font-size: 13px; }
.project-meta { margin: 0; border-top: 1px solid var(--app-border); font-size: 13px; }
.project-meta > div { display: grid; grid-template-columns: 65px minmax(0, 1fr); gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--app-border); }
.project-meta dt { color: var(--app-muted); }
.project-meta dd { margin: 0; overflow-wrap: anywhere; }
.detail-metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 16px; }
.detail-metrics > div { padding: 9px 11px; background: var(--app-subtle); border-radius: 6px; }
.detail-metrics span, .detail-metrics strong { display: block; }
.detail-metrics span { color: var(--app-muted); font-size: 12px; }
.detail-metrics strong { margin-top: 4px; font-size: 17px; font-variant-numeric: tabular-nums; }
.quick-title { margin: 18px 0 8px; font-size: 13px; font-weight: 650; }
.quick-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.quick-actions .el-button { justify-content: flex-start; margin: 0; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; padding-top: 13px; border-top: 1px solid var(--app-border); }
.detail-actions .el-button { flex: 1; margin: 0; }
.project-form .form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 16px; }
.project-form :deep(.el-date-editor) { width: 100%; }
.project-picker { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.project-picker button { display: grid; gap: 5px; width: 100%; min-height: 48px; padding: 12px; border: 1px solid var(--app-border); border-radius: 8px; background: var(--app-surface); color: inherit; font: inherit; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
.project-picker button[aria-pressed="true"] { border-color: var(--app-accent); background: var(--app-accent-soft); }
.project-picker span { color: var(--app-muted); font-size: 12px; }
@media (max-width: 1170px) {
  .project-workspace { grid-template-columns: minmax(0, 1fr); }
  .project-overview { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 800px) {
  .project-overview { gap: 8px; }
  .project-overview > div { padding: 11px 12px; }
  .project-search { width: 100%; }
  .project-detail-panel { scroll-margin-top: 12px; }
  .detail-heading > div, .detail-metrics > div { min-width: 0; overflow-wrap: anywhere; }
}
@media (max-width: 440px) { .project-form .form-grid { grid-template-columns: minmax(0, 1fr); } }
</style>

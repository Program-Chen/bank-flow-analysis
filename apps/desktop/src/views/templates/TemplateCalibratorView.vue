<template>
  <div class="section">
    <div class="header"><div><h2>新模板校准器</h2><p class="muted">在原始表格中选择表头或数据列，建立可复用的银行流水模板。原始文件只读。</p></div></div>
    <el-form class="toolbar" label-width="76px">
      <el-form-item label="项目"><el-select v-model="projectId" filterable @change="loadFiles"><el-option v-for="item in projects" :key="item.id" :label="`${item.project_name}（${item.project_code}）`" :value="item.id" /></el-select></el-form-item>
      <el-form-item label="原始文件"><el-select v-model="sourceFileId" filterable @change="loadPreview"><el-option v-for="item in files" :key="item.id" :label="`${item.original_filename}（${item.file_type}）`" :value="item.id" /></el-select></el-form-item>
      <el-form-item><el-button type="primary" :disabled="!preview" @click="saveTemplate">保存模板</el-button></el-form-item>
    </el-form>

    <div class="workspace" v-loading="loading">
      <div class="preview-pane">
        <div class="pane-title"><strong>{{ preview?.filename || '请选择原始文件' }}</strong><span>点击单元格或文本行进行标记</span></div>
        <el-tabs v-if="preview?.sheets?.length" v-model="activeSheet">
          <el-tab-pane v-for="sheet in preview.sheets" :key="sheet.name" :label="sheet.name" :name="sheet.name">
            <div class="sheet-scroll"><table class="source-table"><tbody><tr v-for="row in sheet.rows" :key="row.row"><td class="row-number">{{ row.row }}</td><td v-for="(value, index) in row.values" :key="index" :class="{ selected: isSelected(sheet.name, row.row, index + 1) }" @click="selectCell(sheet.name, row.row, index + 1, value)">{{ value || ' ' }}</td></tr></tbody></table></div>
          </el-tab-pane>
        </el-tabs>
        <div v-else-if="preview?.pages?.length" class="pdf-preview"><el-select v-model="activePage" class="page-select"><el-option v-for="page in preview.pages" :key="page.page" :label="`第 ${page.page} 页`" :value="page.page" /></el-select><div v-for="(line, index) in currentPageLines" :key="index" class="pdf-line" :class="{ selected: isSelected(`page-${activePage}`, index + 1, lineColumn(line, index)) }" @click="selectCell(`page-${activePage}`, index + 1, lineColumn(line, index), lineText(line), line.box)">{{ lineText(line) || ' ' }}</div></div>
        <el-empty v-else description="请选择已导入的 XLS/XLSX 或文本型 PDF 文件" />
      </div>
      <aside class="mapping-pane">
        <h3>字段标记</h3><p class="muted">先在左侧点击原始表头，再选择对应标准字段。</p>
        <el-form label-position="top"><el-form-item label="当前选择"><el-input :model-value="selectedLabel || '未选择'" disabled /></el-form-item><el-form-item label="标准字段"><el-select v-model="selectedField" clearable filterable placeholder="选择字段" @change="assignField"><el-option v-for="field in standardFields" :key="field.value" :label="field.label" :value="field.value" /></el-select></el-form-item></el-form>
        <div class="mapping-list"><div v-for="field in standardFields" :key="field.value" class="mapping-item"><span>{{ field.label }}</span><el-tag v-if="mapping[field.value]" size="small" closable @close="delete mapping[field.value]">{{ mapping[field.value].label }}</el-tag><span v-else class="empty">未设置</span></div></div>
        <el-divider /><el-form label-position="top"><el-form-item label="模板名称"><el-input v-model="templateName" placeholder="例如：某银行网银流水模板" /></el-form-item><el-form-item label="银行名称"><el-input v-model="bankName" placeholder="可填写银行名称" /></el-form-item></el-form>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import axios from 'axios'
import { createTemplate, fetchProjectFiles, fetchProjects, fetchTemplatePreview } from '../../api/projects'
import type { Project, SourceFile } from '../../types/project'

const projects = ref<Project[]>([]); const files = ref<SourceFile[]>([]); const projectId = ref(''); const sourceFileId = ref(''); const preview = ref<any>(null); const loading = ref(false); const activeSheet = ref(''); const activePage = ref(1); const selectedField = ref(''); const selectedLabel = ref(''); const templateName = ref(''); const bankName = ref('');
const mapping = ref<Record<string, any>>({})
const standardFields = [{ value: 'transaction_date', label: '交易日期' }, { value: 'transaction_time', label: '交易时间' }, { value: 'account_name', label: '本方户名' }, { value: 'account_number', label: '本方账号' }, { value: 'card_number', label: '本方卡号' }, { value: 'currency', label: '币种' }, { value: 'transaction_type', label: '交易类型' }, { value: 'transaction_amount', label: '交易金额' }, { value: 'debit_credit_flag', label: '借贷标志' }, { value: 'income_amount', label: '收入' }, { value: 'expense_amount', label: '支出' }, { value: 'balance', label: '余额' }, { value: 'counterparty_name', label: '交易对手' }, { value: 'counterparty_account', label: '交易对手账号' }, { value: 'counterparty_bank', label: '对方开户行' }, { value: 'counterparty_bank_code', label: '对方开户行号' }, { value: 'transaction_summary', label: '摘要' }, { value: 'transaction_branch', label: '交易网点/处理行' }, { value: 'operator_name', label: '操作员' }, { value: 'subject_number', label: '科目号' }, { value: 'transaction_code', label: '交易码' }, { value: 'bank_serial_number', label: '银行流水号' }]
const currentPageLines = computed(() => preview.value?.pages?.find((page: any) => page.page === activePage.value)?.lines || [])
function isSelected(scope: string, row: number, column: number) { return Object.values(mapping.value).some((item: any) => item.scope === scope && item.row === row && item.column === column) }
function lineText(line: any) { return typeof line === 'string' ? line : line?.text || '' }
function lineColumn(line: any, index: number) { return line?.box ? Math.max(1, Math.round(line.box[0] / 20) + 1) : index + 1 }
function selectCell(scope: string, row: number, column: number, value: string, box?: number[]) { selectedLabel.value = `${scope} / 第${row}行第${column}列：${value}`; (selectCell as any).current = { scope, row, column, value, box }; selectedField.value = '' }
function assignField(field: string) { const current = (selectCell as any).current; if (field && current) mapping.value[field] = { ...current, label: selectedLabel.value } }
async function loadFiles() { files.value = await fetchProjectFiles(projectId.value); sourceFileId.value = files.value[0]?.id || ''; await loadPreview() }
async function loadPreview() { if (!projectId.value || !sourceFileId.value) return; loading.value = true; try { preview.value = await fetchTemplatePreview(projectId.value, sourceFileId.value); activeSheet.value = preview.value.sheets?.[0]?.name || ''; activePage.value = 1; mapping.value = {} } catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '加载预览失败' : '加载预览失败') } finally { loading.value = false } }
async function saveTemplate() { if (!preview.value || !templateName.value.trim()) { ElMessage.warning('请填写模板名称并选择原始文件'); return }; try { await createTemplate({ template_name: templateName.value.trim(), bank_name: bankName.value || '未识别银行', file_type: preview.value.file_type, field_mapping: mapping.value, header_features: { selected_cells: mapping.value }, structure_features: { source_filename: preview.value.filename } }); ElMessage.success('模板已保存到模板库') } catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '保存模板失败' : '保存模板失败') } }
async function init() { projects.value = await fetchProjects(); if (projects.value.length) { projectId.value = projects.value[0].id; await loadFiles() } }
onMounted(init)
</script>

<style scoped>
.header { margin-bottom: 16px; } h2 { margin: 0 0 8px; }.toolbar { display: flex; flex-wrap: wrap; gap: 0 16px; }.toolbar .el-select { width: 300px; }.workspace { display: grid; grid-template-columns: minmax(0, 1fr) 330px; gap: 16px; margin-top: 8px; min-height: 620px; }.preview-pane,.mapping-pane { border: 1px solid light-dark(#e5ebf3, var(--app-border)); background: light-dark(#fff, var(--app-surface)); }.pane-title { display: flex; justify-content: space-between; padding: 14px 16px; border-bottom: 1px solid light-dark(#edf1f6, var(--app-border)); color: light-dark(#64748b, var(--app-muted)); }.sheet-scroll { height: 555px; overflow: auto; }.source-table { border-collapse: collapse; min-width: 100%; font-size: 13px; }.source-table td { border: 1px solid light-dark(#e4eaf2, var(--app-border)); padding: 8px 10px; white-space: nowrap; cursor: crosshair; }.source-table td:hover,.source-table td.selected,.pdf-line:hover,.pdf-line.selected { background: light-dark(#e8f2ff, var(--app-subtle)); color: light-dark(#1667c8, var(--app-link)); }.row-number { position: sticky; left: 0; background: light-dark(#f7f9fc, var(--app-surface)); color: light-dark(#94a3b8, var(--app-muted)); text-align: center; }.mapping-pane { padding: 18px; }.mapping-pane h3 { margin: 0 0 8px; }.mapping-list { max-height: 285px; overflow: auto; }.mapping-item { display: flex; justify-content: space-between; gap: 8px; align-items: center; padding: 9px 0; border-bottom: 1px solid light-dark(#f0f3f7, var(--app-border)); font-size: 13px; }.empty { color: light-dark(#a0aec0, var(--app-muted)); }.pdf-preview { height: 555px; padding: 14px; overflow: auto; background: light-dark(#f7f9fc, var(--app-surface)); }.page-select { width: 160px; margin-bottom: 12px; }.pdf-line { padding: 8px 10px; border-bottom: 1px dashed light-dark(#dce4ef, var(--app-border)); cursor: crosshair; white-space: pre-wrap; font-family: monospace; }
@media (max-width: 1000px) { .workspace { grid-template-columns: 1fr; } }
</style>

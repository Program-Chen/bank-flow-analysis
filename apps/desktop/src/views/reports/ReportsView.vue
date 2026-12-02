<template>
  <div class="section">
    <div class="header">
      <div>
        <h2>{{ pageTitle('/reports') }}</h2>
      </div>
    </div>

    <div class="report-toolbar">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="项目范围">
          <el-select v-model="projectId" placeholder="请选择项目" filterable>
            <el-option
              v-for="project in projects"
              :key="project.id"
              :label="`${project.project_name}（${project.project_code}）`"
              :value="project.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="文件格式"><el-segmented v-model="exportFormat" :options="formatOptions" /></el-form-item>
        <el-form-item class="export-action">
          <el-button type="primary" :loading="loading" :disabled="!projectId" @click="downloadReport">
            生成 {{ formatLabel }} 报告
          </el-button>
        </el-form-item>
      </el-form>
    </div>
    <h3 class="section-title">选择报告内容</h3>
    <div class="report-grid"><button v-for="item in reportTypes" :key="item.value" class="report-option" :class="{selected:reportType===item.value}" @click="reportType=item.value"><span class="option-title">{{ item.label }}</span><span>{{ item.description }}</span><el-icon v-if="reportType===item.value"><Check /></el-icon></button></div>
    <div class="scope-notice"><el-icon><InfoFilled /></el-icon><span>仅纳入已通过校验或人工复核的流水，每笔交易保留原始文件、页码和行号。</span></div>
    <div v-if="analysisNeedsAttention" class="scope-notice scope-warning"><el-icon><Warning /></el-icon><span>{{ analysisWarning }}</span></div>
    <div class="history-head"><h3 class="section-title">最近导出</h3><el-button :disabled="!projectId" @click="loadHistory">刷新</el-button></div>
    <el-table :data="history" stripe empty-text="当前项目尚未导出报告"><el-table-column prop="report_type" label="报告类型" min-width="180"/><el-table-column prop="format" label="格式" width="90"><template #default="{row}">{{ String(row.format||'').toUpperCase() }}</template></el-table-column><el-table-column label="生成口径" min-width="230"><template #default="{row}"><div class="history-scope" v-if="row.data_version!==undefined"><strong>{{ reportAnalysisStatus(row) }}</strong><span>数据版本 {{ row.data_version }} / 已分析 {{ row.analyzed_version }}</span></div><span v-else class="muted">旧记录未保存分析口径</span></template></el-table-column><el-table-column prop="filename" label="文件名" min-width="280" show-overflow-tooltip/><el-table-column prop="created_at" label="导出时间" width="180"><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column><el-table-column label="操作" width="190" fixed="right"><template #default="{row}"><el-button type="primary" link :loading="openingId===row.id" @click="openHistory(row)">打开文件</el-button><el-button link :loading="regeneratingId===row.id" @click="regenerate(row)">重新生成</el-button></template></el-table-column></el-table>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Check, Info as InfoFilled, TriangleAlert as Warning } from '@lucide/vue'
import axios from 'axios'
import { downloadProjectReport, fetchAnalysisState, fetchProjects, fetchReportHistory, fetchSystemSettings, openGeneratedReport } from '../../api/projects'
import { formatLocalDateTime } from '../../utils/datetime'
import type { Project } from '../../types/project'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'

const route = useRoute()

const projects = ref<Project[]>([])
const projectId = ref('')
const reportType = ref('综合报告')
const loading = ref(false)
const exportFormat = ref('excel')
const history = ref<any[]>([])
const openingId = ref('')
const regeneratingId = ref('')
const systemSettings = ref<any>({})
const analysisState = ref<any>({status:'current',data_version:0,analyzed_version:0})
const formatOptions = [{ label: 'Excel', value: 'excel' }, { label: 'Word', value: 'word' }, { label: 'PDF', value: 'pdf' }]
const formatLabel = computed(() => formatOptions.find((item) => item.value === exportFormat.value)?.label || 'Excel')
const baseReportTypes = [
  {label:'项目综合报告',value:'综合报告',description:'人员、账户、交易对手、风险线索和重点流水'},
  {label:'人员资金画像',value:'人员资金画像',description:'汇总人员名下全部账户的对外收支与内部划转'},
  {label:'账户画像',value:'账户画像',description:'单账户收支规模、行为特征和对手分布'},
  {label:'交易对手分析',value:'交易对手',description:'交易次数、金额、时间范围和明细依据'},
  {label:'风险线索清单',value:'风险线索',description:'规则、计算过程、涉及交易和人工核查状态'},
  {label:'重点交易明细',value:'重点交易明细',description:'重点、异常及人工标记流水的证据定位'},
  {label:'数据质量报告',value:'数据完整率',description:'字段完整度、复核状态、余额校验和分析盲区'},
  {label:'交易时间分析',value:'时间分析',description:'按日、月和时段汇总的活跃度与收支变化'}]
const reportTypes = computed(() => systemSettings.value.enable_enhanced_result_ui ? [
  {label:'主体增强综合报告',value:'主体增强综合报告',description:'在综合报告中增加身份职权、专项资金、支持依据、正常解释和缺失材料'},
  ...baseReportTypes,
] : baseReportTypes)
const analysisNeedsAttention = computed(() => analysisState.value.status!=='current'||Number(analysisState.value.data_version||0)!==Number(analysisState.value.analyzed_version||0))
const analysisWarning = computed(() => `当前项目数据版本为 ${Number(analysisState.value.data_version||0)}，风险分析完成到版本 ${Number(analysisState.value.analyzed_version||0)}（${analysisStatusLabel(analysisState.value.status)}）。现在导出会在报告中明确标注该差异。`)
async function loadHistory(){history.value=projectId.value?await fetchReportHistory(projectId.value):[]}
async function openHistory(row:any){openingId.value=row.id;try{await openGeneratedReport(projectId.value,row.filename);ElMessage.success('已用默认程序打开报告')}catch(error:any){ElMessage.error(error?.response?.data?.detail||'打开报告失败')}finally{openingId.value=''}}
async function regenerate(row:any){regeneratingId.value=row.id;reportType.value=row.report_type||'综合报告';exportFormat.value=({xlsx:'excel',docx:'word',pdf:'pdf',excel:'excel',word:'word'} as Record<string,string>)[String(row.format||'').toLowerCase()]||'excel';try{await downloadReport()}finally{regeneratingId.value=''}}

async function loadProjects() {
  ;[projects.value, systemSettings.value] = await Promise.all([fetchProjects(), fetchSystemSettings()])
  if (projects.value.length) projectId.value = resolveProjectId(projects.value, route.query.project_id)
}

async function loadAnalysisState(){analysisState.value=projectId.value?await fetchAnalysisState(projectId.value):{status:'current',data_version:0,analyzed_version:0}}

async function downloadReport() {
  if (!projectId.value) return
  await loadAnalysisState()
  if(analysisNeedsAttention.value){
    try{await ElMessageBox.confirm(`${analysisWarning.value}\n\n报告中的账户和流水统计可能包含新数据，但风险线索可能仍是较早结果。建议先到文件导入页完成分析更新。是否仍要生成带警示的报告？`,'分析结果尚未完全更新',{confirmButtonText:'仍然生成',cancelButtonText:'暂不生成',type:'warning'})}catch{return}
  }
  loading.value = true
  try {
    const { blob, filename } = await downloadProjectReport(projectId.value, reportType.value, exportFormat.value)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename || `银行流水-${reportType.value}`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('报告已生成并开始下载')
    await loadHistory()
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.data instanceof Blob) {
      ElMessage.error('报告生成失败，请检查项目数据')
    } else {
      ElMessage.error('报告生成失败')
    }
  } finally {
    loading.value = false
  }
}

onMounted(loadProjects)
watch(projectId,async value=>{rememberProjectId(value);await Promise.all([loadHistory(),loadAnalysisState()])})
function analysisStatusLabel(status:string){return({current:'已更新',queued:'等待更新',running:'正在更新',stale:'有新流水尚未分析',failed:'最近更新失败'} as Record<string,string>)[status]||status||'状态未知'}
function reportAnalysisStatus(row:any){return row.analysis_is_stale?'导出时未完全更新':analysisStatusLabel(row.analysis_status)}
</script>

<style scoped>
.header{margin-bottom:16px}.report-toolbar{padding:16px 0;border-top:1px solid light-dark(#dce5ef, var(--app-border));border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.report-toolbar .el-form{display:grid;grid-template-columns:minmax(280px,1fr) 300px auto;gap:18px;align-items:end;max-width:1040px}.report-toolbar .el-form-item{margin:0}.el-select{width:100%}.export-action :deep(.el-form-item__content){justify-content:flex-end}.section-title{margin:22px 0 12px;font-size:16px}.report-grid{display:grid;grid-template-columns:repeat(4,minmax(180px,1fr));gap:10px}.report-option{position:relative;min-height:104px;padding:15px;text-align:left;border:1px solid light-dark(#dce5ef, var(--app-border));border-radius:5px;background:light-dark(#fff, var(--app-surface));color:light-dark(#718096, var(--app-muted));cursor:pointer}.report-option:hover,.report-option.selected{border-color:light-dark(#4d8bc9, var(--app-link));background:light-dark(#f6faff, var(--app-surface))}.report-option.selected{box-shadow:inset 3px 0 light-dark(#2f78c4, var(--app-link))}.report-option .el-icon{position:absolute;right:12px;top:12px;color:light-dark(#2372ba, var(--app-link))}.option-title{display:block;margin-bottom:8px;color:light-dark(#21364f, var(--app-link));font-weight:650}.scope-notice{display:flex;align-items:center;gap:8px;margin-top:14px;padding:10px 12px;background:light-dark(#f4f7fb, var(--app-surface));color:light-dark(#65758a, var(--app-muted));font-size:13px}.scope-warning{background:light-dark(#fff8e8, var(--app-warning-soft));color:light-dark(#8b5b12, var(--app-warning));border-left:3px solid light-dark(#d69b2d, var(--app-warning))}.history-scope{display:flex;flex-direction:column;gap:3px}.history-scope span{color:light-dark(#77869a, var(--app-muted));font-size:12px}.history-head{display:flex;align-items:center;justify-content:space-between}.history-head .section-title{margin-bottom:12px}h2{margin:0 0 8px}@media(max-width:1100px){.report-grid{grid-template-columns:repeat(2,1fr)}}
@media(max-width:1050px){.report-toolbar .el-form{grid-template-columns:minmax(0,1fr);gap:12px}.export-action :deep(.el-form-item__content){justify-content:flex-start}}
@media(max-width:800px){.report-grid{grid-template-columns:minmax(0,1fr)}.report-option{min-height:80px}.scope-notice{align-items:flex-start;line-height:1.6}.history-head{flex-wrap:wrap;gap:8px}}
</style>

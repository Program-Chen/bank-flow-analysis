<template>
  <div class="request-page">
    <div class="page-header">
      <div><h2>{{ pageTitle('/flow-requests') }}</h2></div>
      <div class="header-actions"><el-button @click="openAddDialog">手动添加账户</el-button><el-button type="primary" @click="goImport">导入已调取流水</el-button></div>
    </div>

    <section class="filter-band">
      <label><span>项目</span><el-select v-model="projectId" @change="projectChanged"><el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id"/></el-select></label>
      <label class="search-field"><span>搜索</span><el-input v-model="keyword" clearable placeholder="账户名称、账号、开户行或调取原因"/></label>
      <label><span>发现位置</span><el-select v-model="direction" clearable placeholder="全部位置"><el-option label="资金来源" value="source"/><el-option label="资金去向" value="destination"/><el-option label="其他中断点" value="unknown"/></el-select></label>
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </section>

    <section class="summary-strip">
      <button v-for="item in summaryItems" :key="item.value" :class="{active:status===item.value}" type="button" @click="setSummaryStatus(item.value)">
        <span>{{ item.label }}</span><strong>{{ item.count }}</strong><small>{{ item.description }}</small>
      </button>
    </section>

    <div class="table-heading">
      <div><strong>账户清单</strong><span>当前显示 {{ filteredItems.length }} / {{ items.length }} 个账户</span></div>
      <div v-if="selectedRequestItems.length" class="batch-actions">
        <strong>已选 {{ selectedRequestItems.length }} 个</strong>
        <el-button v-if="selectedPendingItems.length" type="primary" :loading="batchUpdating" @click="batchMarkObtained">标记已调取（{{ selectedPendingItems.length }}）</el-button>
        <el-button v-if="selectedExcludableItems.length" type="danger" plain :loading="batchUpdating" @click="batchSetStatus(selectedExcludableItems,'excluded')">批量排除（{{ selectedExcludableItems.length }}）</el-button>
        <el-button v-if="selectedExcludedItems.length" plain :loading="batchUpdating" @click="batchSetStatus(selectedExcludedItems,'pending')">重新加入（{{ selectedExcludedItems.length }}）</el-button>
        <el-button text @click="clearRequestSelection">取消选择</el-button>
      </div>
      <el-button v-else-if="hasFilters" text type="primary" @click="clearFilters">显示全部</el-button>
    </div>
    <el-table ref="requestTableRef" :data="filteredItems" row-key="id" border stripe height="calc(100vh - 330px)" v-loading="loading" :empty-text="requestEmptyText" @selection-change="selectedRequestItems = $event">
      <el-table-column type="selection" width="48" :selectable="isRequestSelectable" />
      <el-table-column prop="status" width="190" sortable>
        <template #header><TableColumnFilter label="办理状态" mode="select" :load-options="() => columnOptions('status')" v-model="columnFilters.status"/></template>
        <template #default="{row}"><el-tag :type="statusTag(row.status)">{{ statusLabel(row.status) }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="account_name" min-width="175" sortable show-overflow-tooltip>
        <template #header><TableColumnFilter label="账户名称" mode="select" :load-options="() => columnOptions('account_name')" v-model="columnFilters.account_name"/></template>
        <template #default="{row}"><strong class="account-name">{{ row.account_name || '名称待核实' }}</strong></template>
      </el-table-column>
      <el-table-column prop="account_number" min-width="210" sortable>
        <template #header><TableColumnFilter label="银行账号" mode="select" :load-options="() => columnOptions('account_number')" v-model="columnFilters.account_number"/></template>
      </el-table-column>
      <el-table-column prop="bank_name" min-width="190" sortable show-overflow-tooltip>
        <template #header><TableColumnFilter label="开户银行" mode="select" :load-options="() => columnOptions('bank_name')" v-model="columnFilters.bank_name"/></template>
        <template #default="{row}">{{ row.bank_name || '待核实' }}</template>
      </el-table-column>
      <el-table-column prop="trace_direction" width="125" sortable>
        <template #header><TableColumnFilter label="发现位置" mode="select" :load-options="() => columnOptions('trace_direction')" v-model="columnFilters.trace_direction"/></template>
        <template #default="{row}">{{ directionLabel(row.trace_direction) }}</template>
      </el-table-column>
      <el-table-column prop="reason" min-width="280" sortable show-overflow-tooltip>
        <template #header><TableColumnFilter label="为什么需要调取" mode="select" :load-options="() => columnOptions('reason')" v-model="columnFilters.reason"/></template>
        <template #default="{row}"><span class="reason-text">{{ row.reason || '资金路径在该账户中断，需要补充流水' }}</span></template>
      </el-table-column>
      <el-table-column label="导入结果" min-width="300" show-overflow-tooltip>
        <template #default="{row}">
          <div v-if="row.status==='imported'" class="import-result">
            <strong>{{ row.imported_account_number || row.account_number }}</strong>
            <span>{{ row.imported_source_filename || '已在当前项目找到该账户流水' }}<template v-if="row.imported_transaction_count"> · {{ row.imported_transaction_count }} 笔</template></span>
          </div>
          <span v-else class="muted-result">{{ row.status==='obtained' ? '材料已取得，等待成功解析入库' : '尚未在当前项目找到该账户流水' }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="updated_at" width="175" sortable>
        <template #header><TableColumnFilter label="最近更新" mode="date" v-model="columnFilters.updated_at"/></template>
        <template #default="{row}">{{ formatLocalDateTime(row.updated_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="235" fixed="right">
        <template #default="{row}">
          <el-button v-if="row.status==='pending'" link type="primary" @click="markObtained(row)">标记已调取</el-button>
          <el-button v-if="row.status==='obtained'" link type="primary" @click="goImport">去导入</el-button>
          <el-button v-if="row.status==='excluded'" link type="primary" @click="setStatus(row,'pending')">重新加入</el-button>
          <el-button v-if="row.status!=='imported'&&row.status!=='excluded'" link type="danger" @click="setStatus(row,'excluded')">排除</el-button>
          <span v-if="row.status==='imported'" class="imported-text">已调取并导入项目</span>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="addVisible" title="添加待调取账户" width="620px">
      <el-alert title="手动添加适用于笔录、合同或其他材料中发现，但尚未出现在资金追踪结果里的账户。" type="info" :closable="false"/>
      <el-form label-width="92px" class="add-form">
        <el-form-item label="账户名称"><el-input v-model="addForm.account_name" placeholder="人员、公司或单位名称"/></el-form-item>
        <el-form-item label="银行账号" required><el-input v-model="addForm.account_number" placeholder="请输入需要调取的账号"/></el-form-item>
        <el-form-item label="开户银行"><el-input v-model="addForm.bank_name"/></el-form-item>
        <el-form-item label="发现位置"><el-segmented v-model="addForm.trace_direction" :options="[{label:'资金来源',value:'source'},{label:'资金去向',value:'destination'},{label:'其他',value:'unknown'}]"/></el-form-item>
        <el-form-item label="调取原因"><el-input v-model="addForm.reason" type="textarea" :rows="3" placeholder="说明需要调取该账户流水的原因"/></el-form-item>
      </el-form>
      <template #footer><el-button @click="addVisible=false">取消</el-button><el-button type="primary" :loading="adding" @click="addAccount">加入清单</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshCw as Refresh } from '@lucide/vue'
import { addFlowRequestAccount, fetchFlowRequestAccounts, fetchProjects, updateFlowRequestAccount } from '../../api/projects'
import type { FlowRequestAccount, FlowRequestAccountPayload, Project } from '../../types/project'
import TableColumnFilter from '../../components/TableColumnFilter.vue'
import { formatLocalDateTime } from '../../utils/datetime'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { runBatch } from '../../utils/batch'
import { apiErrorText } from '../../utils/display'
import { buildTableFilterOptions, filterTableRows, hasTableFilterValue } from '../../utils/tableFilters'

const route=useRoute(),router=useRouter()
const projects=ref<Project[]>([]),projectId=ref(''),items=ref<FlowRequestAccount[]>([]),loading=ref(false),adding=ref(false),addVisible=ref(false)
const requestTableRef=ref(),selectedRequestItems=ref<FlowRequestAccount[]>([]),batchUpdating=ref(false)
const keyword=ref(''),status=ref('pending'),direction=ref('')
const columnFilters=reactive<Record<string,any>>({status:[],account_name:[],account_number:[],bank_name:[],trace_direction:[],reason:[],updated_at:[]})
const directionOptions=[{label:'资金来源',value:'source'},{label:'资金去向',value:'destination'},{label:'其他中断点',value:'unknown'}]
const addForm=reactive<FlowRequestAccountPayload>({account_number:'',account_name:'',bank_name:'',trace_direction:'destination',reason:''})
const statusCounts=computed(()=>({all:items.value.length,pending:items.value.filter(item=>item.status==='pending').length,obtained:items.value.filter(item=>item.status==='obtained').length,imported:items.value.filter(item=>item.status==='imported').length,excluded:items.value.filter(item=>item.status==='excluded').length}))
const summaryItems=computed(()=>[
  {label:'待调取',value:'pending',count:statusCounts.value.pending,description:'尚未取得流水'},
  {label:'已调取待导入',value:'obtained',count:statusCounts.value.obtained,description:'材料已取得'},
  {label:'已调取并导入项目',value:'imported',count:statusCounts.value.imported,description:'已自动继续分析'},
  {label:'全部账户',value:'all',count:statusCounts.value.all,description:`已排除 ${statusCounts.value.excluded} 个`},
])
const selectedPendingItems=computed(()=>selectedRequestItems.value.filter(item=>item.status==='pending'))
const selectedExcludableItems=computed(()=>selectedRequestItems.value.filter(item=>item.status==='pending'||item.status==='obtained'))
const selectedExcludedItems=computed(()=>selectedRequestItems.value.filter(item=>item.status==='excluded'))
const hasFilters=computed(()=>status.value!=='all'||!!direction.value||!!keyword.value.trim()||Object.values(columnFilters).some(hasTableFilterValue))
const requestEmptyText=computed(()=>items.value.length&&hasFilters.value?'没有符合当前条件的账户，请调整条件或点击“显示全部”':'暂未发现需要调取流水的账户')
function matchesRequestScope(item:FlowRequestAccount){
  if(status.value!=='all'&&item.status!==status.value)return false
  if(direction.value&&item.trace_direction!==direction.value)return false
  const query=keyword.value.trim().toLowerCase()
  if(query&&!['account_name','account_number','bank_name','reason'].some(key=>String((item as any)[key]||'').toLowerCase().includes(query)))return false
  return true
}
const requestFilterModes={updated_at:'date'} as const
function requestRowsForOptions(excludedKey:string){return filterTableRows(items.value.filter(matchesRequestScope),columnFilters,{excludedKey,modes:requestFilterModes})}
const filteredItems=computed(()=>filterTableRows(items.value.filter(matchesRequestScope),columnFilters,{modes:requestFilterModes}))

function statusLabel(value:string){return({pending:'待调取',obtained:'已调取待导入',imported:'已调取并导入项目',excluded:'已排除'} as any)[value]||value}
function statusTag(value:string){return value==='imported'?'success':value==='excluded'?'info':value==='obtained'?'primary':'warning'}
function directionLabel(value:string){return value==='source'?'资金来源':value==='destination'?'资金去向':'其他中断点'}
function columnOptions(key:keyof FlowRequestAccount){return buildTableFilterOptions(requestRowsForOptions(String(key)),String(key),{label:value=>key==='status'?statusLabel(value):key==='trace_direction'?directionLabel(value):value})}
function clearFilters(){status.value='all';direction.value='';keyword.value='';for(const key of Object.keys(columnFilters))columnFilters[key]=[]}
function setSummaryStatus(value:string){status.value=value;clearRequestSelection()}
function isRequestSelectable(row:FlowRequestAccount){return row.status!=='imported'}
function clearRequestSelection(){requestTableRef.value?.clearSelection();selectedRequestItems.value=[]}
function openAddDialog(){Object.assign(addForm,{account_number:'',account_name:'',bank_name:'',trace_direction:'destination',reason:''});addVisible.value=true}
function goImport(){router.push({path:'/imports',query:{project_id:projectId.value}})}

async function load(){if(!projectId.value)return;loading.value=true;try{items.value=await fetchFlowRequestAccounts(projectId.value)}catch(error){ElMessage.error(apiErrorText(error,'待调取流水清单加载失败'))}finally{loading.value=false}}
async function projectChanged(){rememberProjectId(projectId.value);status.value='pending';direction.value='';keyword.value='';for(const key of Object.keys(columnFilters))columnFilters[key]=[];clearRequestSelection();await router.replace({path:'/flow-requests',query:{project_id:projectId.value}});await load()}
async function setStatus(row:FlowRequestAccount,nextStatus:string,note=''){try{await updateFlowRequestAccount(projectId.value,row.id,{status:nextStatus,note});await load();ElMessage.success('办理状态已更新')}catch(error){ElMessage.error(apiErrorText(error,'状态更新失败'))}}
async function markObtained(row:FlowRequestAccount){try{const result=await ElMessageBox.prompt('可填写调取批次、材料位置或其他备注。','标记为已调取',{confirmButtonText:'确认',cancelButtonText:'取消',inputValue:row.note||'',inputPlaceholder:'选填'});await setStatus(row,'obtained',result.value||'')}catch(error:any){if(error!=='cancel'&&error!=='close')ElMessage.error('操作未完成')}}
async function batchMarkObtained(){
  if(!selectedPendingItems.value.length)return
  try{
    const result=await ElMessageBox.prompt(`将所选 ${selectedPendingItems.value.length} 个账户标记为“已调取待导入”。可填写本批次共用备注。`,'批量标记已调取',{confirmButtonText:'确认标记',cancelButtonText:'取消',inputPlaceholder:'调取批次、材料位置等（选填）'})
    await batchSetStatus(selectedPendingItems.value,'obtained',result.value||'',false)
  }catch(error:any){if(error!=='cancel'&&error!=='close')ElMessage.error('批量操作未完成')}
}
async function batchSetStatus(targets:FlowRequestAccount[],nextStatus:string,note='',needConfirm=true){
  if(!targets.length)return
  const action=nextStatus==='excluded'?'排除':nextStatus==='pending'?'重新加入':'标记已调取'
  if(needConfirm){try{await ElMessageBox.confirm(`确定将所选 ${targets.length} 个账户批量${action}吗？`,`批量${action}`,{type:nextStatus==='excluded'?'warning':'info',confirmButtonText:`确认${action}`,cancelButtonText:'取消'})}catch{return}}
  batchUpdating.value=true
  try{
    const result=await runBatch(targets,item=>updateFlowRequestAccount(projectId.value,item.id,{status:nextStatus,note}),5)
    clearRequestSelection();await load()
    if(result.failed.length)ElMessage.warning(`已处理 ${result.succeeded.length} 个，${result.failed.length} 个失败`)
    else ElMessage.success(`已批量${action} ${result.succeeded.length} 个账户`)
  }finally{batchUpdating.value=false}
}
async function addAccount(){if(!addForm.account_number.trim()){ElMessage.warning('请输入银行账号');return}adding.value=true;try{await addFlowRequestAccount(projectId.value,{...addForm});addVisible.value=false;status.value='pending';await load();ElMessage.success('已加入待调取流水清单')}catch(error){ElMessage.warning(apiErrorText(error,'加入清单失败'))}finally{adding.value=false}}

onMounted(async()=>{projects.value=await fetchProjects();if(projects.value.length){projectId.value=resolveProjectId(projects.value,route.query.project_id);await load()}})
</script>

<style scoped>
.request-page{min-width:980px}.page-header{display:flex;align-items:flex-start;justify-content:space-between;gap:24px;padding-bottom:16px;border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.page-header h2{margin:0;color:light-dark(#1c3553, var(--app-link));font-size:22px}.page-header p{margin:7px 0 0;color:light-dark(#718096, var(--app-muted))}.header-actions{display:flex;gap:8px}.filter-band{display:grid;grid-template-columns:320px minmax(320px,1fr) 190px auto;align-items:end;gap:14px;padding:14px 16px;background:light-dark(#f7f9fc, var(--app-surface));border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.filter-band label span{display:block;margin-bottom:6px;color:light-dark(#5c6d82, var(--app-muted));font-size:12px}.filter-band .el-select,.filter-band .el-input{width:100%}.summary-strip{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid light-dark(#d9e3ee, var(--app-border));margin-top:14px}.summary-strip button{min-width:0;padding:13px 16px;border:0;border-right:1px solid light-dark(#dfe7f0, var(--app-border));background:light-dark(#fff, var(--app-surface));text-align:left;cursor:pointer}.summary-strip button:last-child{border-right:0}.summary-strip button:hover,.summary-strip button.active{background:light-dark(#edf5fe, var(--app-surface));box-shadow:inset 0 3px light-dark(#2b75b9, var(--app-link))}.summary-strip span,.summary-strip small{display:block;color:light-dark(#6e7e91, var(--app-muted))}.summary-strip strong{display:block;margin:3px 0;color:light-dark(#213c5f, var(--app-link));font-size:22px}.summary-strip small{font-size:11px}.table-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:15px 2px 9px}.table-heading>div:first-child>strong,.table-heading>div:first-child>span{display:block}.table-heading>div:first-child>span{margin-top:3px;color:light-dark(#7b8899, var(--app-muted));font-size:12px}.batch-actions{display:flex;align-items:center;justify-content:flex-end;gap:8px}.batch-actions strong{color:light-dark(#315f8e, var(--app-link));font-size:13px}.account-name{color:light-dark(#263f5e, var(--app-link))}.reason-text{color:light-dark(#52667f, var(--app-muted))}.import-result strong,.import-result span{display:block}.import-result strong{color:light-dark(#20835f, var(--app-accent))}.import-result span,.muted-result{margin-top:3px;color:light-dark(#738297, var(--app-muted));font-size:12px}.imported-text{color:light-dark(#20835f, var(--app-accent));font-size:12px}.add-form{margin-top:16px}.add-form :deep(.el-segmented){width:100%}
.request-page{min-width:0}
.filter-band{grid-template-columns:minmax(180px,280px) minmax(180px,1fr) 170px auto;border-left:0;border-right:0;background:light-dark(#f5f7f6, var(--app-surface))}
.batch-actions{flex-wrap:wrap}
@media(max-width:1000px){.filter-band{grid-template-columns:1fr 1fr}.table-heading{align-items:flex-start;flex-wrap:wrap}}
@media(max-width:760px){.filter-band{grid-template-columns:minmax(0,1fr);padding:12px 0}.summary-strip{grid-template-columns:repeat(2,minmax(0,1fr))}.summary-strip button{padding:10px;border-bottom:1px solid light-dark(#e1e7e3, var(--app-border))}.summary-strip strong{font-size:19px}.header-actions{flex-wrap:wrap}.batch-actions{justify-content:flex-start}}
</style>

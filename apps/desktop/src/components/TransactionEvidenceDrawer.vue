<template>
  <el-drawer :model-value="modelValue" title="流水详情与原始证据" size="880px" class="app-detail-drawer app-detail-drawer--narrow" destroy-on-close @update:model-value="$emit('update:modelValue',$event)">
    <div v-if="transaction" class="drawer-scroll-body">
      <div class="detail-heading"><strong>{{ transaction.transaction_date }} {{ transaction.transaction_time || '' }}</strong><el-tag>{{ statusLabel(transaction.verification_status) }}</el-tag></div>
      <div class="trace-entry"><div><strong>查看这笔钱的前后流向</strong><span>点击来源或去向对象，可继续追踪下一层</span></div><el-button type="primary" :disabled="!traceable" @click="openTrace">查看资金来源和去向</el-button></div>
      <h4>金额与本方账户</h4>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="收入"><span class="income">{{ money(transaction.income_amount) }}</span></el-descriptions-item>
        <el-descriptions-item label="支出"><span class="expense">{{ money(transaction.expense_amount) }}</span></el-descriptions-item>
        <el-descriptions-item label="余额">{{ money(transaction.balance) }}</el-descriptions-item>
        <el-descriptions-item label="开户行">{{ transaction.bank_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="本方户名">{{ transaction.account_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="本方账号">{{ transaction.account_number || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.card_number" label="银行卡号">{{ transaction.card_number }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.account_id_number" label="证件号码">{{ transaction.account_id_number }}</el-descriptions-item>
      </el-descriptions>
      <h4>交易对手</h4>
      <div class="counterparty-comparison"><div class="comparison-header">字段</div><div class="comparison-header">银行原始值</div><div class="comparison-header">系统标准值</div><template v-for="item in comparison" :key="item.field"><div class="comparison-field">{{ item.field }}</div><div>{{ item.original }}</div><div>{{ item.standard }}</div></template></div>
      <h4>交易与资金说明</h4>
      <el-descriptions :column="1" border>
        <el-descriptions-item label="摘要">{{ transaction.transaction_summary || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.transaction_type" label="银行交易类型">{{ transaction.transaction_type }}</el-descriptions-item>
        <el-descriptions-item label="交易分类">{{ transaction.transaction_category || '待分类' }}</el-descriptions-item>
        <el-descriptions-item label="资金来源">{{ transaction.direct_source_type || '-' }} {{ transaction.direct_source_subtype || '' }}</el-descriptions-item>
        <el-descriptions-item label="资金去向">{{ transaction.direct_destination_type || '-' }} {{ transaction.direct_destination_subtype || '' }}</el-descriptions-item>
        <el-descriptions-item label="交易渠道">{{ transaction.channel_category || transaction.transaction_channel || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.transaction_branch" label="交易网点">{{ transaction.transaction_branch }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.transaction_location" label="交易地点">{{ transaction.transaction_location }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.terminal_number" label="终端编号">{{ transaction.terminal_number }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.operator_name" label="操作员">{{ transaction.operator_name }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.subject_number" label="科目号">{{ transaction.subject_number }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.transaction_code" label="交易码">{{ transaction.transaction_code }}</el-descriptions-item>
        <el-descriptions-item v-if="transaction.counterparty_bank_code" label="对方开户行号">{{ transaction.counterparty_bank_code }}</el-descriptions-item>
      </el-descriptions>
      <div class="evidence-section-title"><h4>原始证据定位</h4><el-tag v-if="evidenceLocations.length > 1" type="warning" effect="plain">{{ evidenceLocations.length }} 份材料出现同一笔交易，仅统计 1 次</el-tag></div>
      <div class="evidence-location-list">
        <div v-for="location in evidenceLocations" :key="`${location.source_file_id}-${location.source_page}-${location.source_row}`" class="evidence-location-card">
          <div><strong>{{ location.original_filename }}</strong><span>第 {{ location.source_page || '-' }} 页 · 第 {{ location.source_row || '-' }} 行</span><small>{{ location.is_analysis_primary ? '当前分析主记录' : '重复来源证据，不重复参加统计' }}</small></div>
          <el-button type="primary" plain :loading="openingSourceFileId===location.source_file_id" @click="openOriginal(location)">打开原始文件</el-button>
        </div>
      </div>
    </div>
  </el-drawer>

  <el-dialog v-model="traceVisible" title="本笔流水的资金来源和去向" width="min(1240px,96vw)" destroy-on-close>
    <div v-if="transaction" class="trace-overview">
      <div class="overview-identity"><span>本笔流水</span><strong>{{ transaction.transaction_date }} {{ transaction.transaction_time || '' }} · {{ transaction.account_name || '本方户名未识别' }}</strong><small>{{ transaction.account_number || '本方账号未识别' }} · {{ transaction.transaction_summary || '无交易摘要' }}</small></div>
      <div class="overview-metric"><span>本笔金额</span><strong :class="isIncome ? 'income' : 'expense'">{{ isIncome ? '+' : '-' }}{{ money(traceAmount) }}</strong></div>
      <div class="overview-metric"><span>{{ isIncome ? '直接付款方' : '直接收款方' }}</span><strong>{{ transaction.counterparty_name || '对方未识别' }}</strong><small>{{ transaction.counterparty_account || '对方账号未识别' }}</small></div>
    </div>
    <div class="trace-toolbar">
      <div><span>查找时间</span><el-segmented v-model="windowDays" :options="windowOptions" @change="runTrace"/></div>
      <div><span>点击后追踪</span><el-segmented v-model="maxDepth" :options="depthOptions"/></div>
      <el-button plain @click="openRequestPage">待调取流水清单 <el-tag v-if="pendingRequestCount" type="warning" size="small">{{ pendingRequestCount }}</el-tag></el-button>
    </div>
    <el-alert class="trace-notice" title="点击任一付款方或收款方：项目中已有该账户流水时继续向下追踪；没有流水时加入待调取清单；账号信息冲突时先核对原始流水。" type="info" :closable="false"/>
    <div class="trace-grid" v-loading="traceLoading">
      <section>
        <div class="trace-section-title"><div><h4>资金来源</h4><small>点击付款方，继续查看更上游的资金来源</small></div><el-tag size="small" type="success" effect="plain">{{ sourceCardCount }} 条</el-tag></div>
        <TraceItem v-if="isIncome" :item="directCounterparty" direction="source" :direct="true" :requested="isRequested(counterpartyReference(directCounterparty))" @drill="drillTrace"/>
        <TraceItem v-for="item in sourceItems" :key="`source-${item.transaction_id}`" :item="item" direction="source" :requested="isRequested(counterpartyReference(item))" @drill="drillTrace"/>
        <el-empty v-if="!traceLoading&&!isIncome&&!sourceItems.length" description="当前时间范围内未找到可说明来源的入账" :image-size="68"/>
      </section>
      <section>
        <div class="trace-section-title"><div><h4>资金去向</h4><small>点击收款方，继续查看下一步资金去向</small></div><el-tag size="small" type="primary" effect="plain">{{ destinationCardCount }} 条</el-tag></div>
        <TraceItem v-if="isExpense" :item="directCounterparty" direction="destination" :direct="true" :requested="isRequested(counterpartyReference(directCounterparty))" @drill="drillTrace"/>
        <TraceItem v-for="item in destinationItems" :key="`destination-${item.transaction_id}`" :item="item" direction="destination" :requested="isRequested(counterpartyReference(item))" @drill="drillTrace"/>
        <el-empty v-if="!traceLoading&&!isExpense&&!destinationItems.length" description="当前时间范围内未找到可说明去向的支出" :image-size="68"/>
      </section>
    </div>

    <section v-if="drillTarget" class="drill-panel" v-loading="drillLoading">
      <div class="drill-head">
        <div><span>下一级追踪</span><strong>{{ drillTarget.counterparty_name || '对方名称未识别' }}</strong><small>{{ counterpartyReference(drillTarget) || '账号未识别' }} · {{ drillDirection === 'source' ? '继续查看资金来源' : '继续查看资金去向' }}</small></div>
        <el-button text @click="closeDrill">收起</el-button>
      </div>
      <div v-if="drillPaths.length" class="drill-paths">
        <div v-for="path in drillPaths" :key="`${path.level}-${path.transaction_ids.join('-')}`" class="drill-path" :class="{untracked:!path.next_account_tracked,conflict:path.account_field_conflict}" role="button" tabindex="0" @click="drillPath(path)" @keydown.enter="drillPath(path)">
          <span class="level-badge">第 {{ path.level }} 层</span>
          <div class="path-main"><b>{{ pathRecord(path).counterparty_name || '对方未识别' }}</b><div class="account-chain"><template v-for="(account,index) in path.account_chain" :key="`${account}-${index}`"><span>{{ account }}</span><i v-if="index < path.account_chain.length - 1">→</i></template></div><em v-if="path.stop_reason">{{ path.stop_reason }}</em></div>
          <strong class="path-amount">{{ money(path.amount) }}</strong>
          <span class="path-action" :class="{conflict:path.account_field_conflict}">{{ pathAction(path) }}</span>
        </div>
      </div>
      <el-empty v-else-if="!drillLoading" description="该账户已导入，但当前时间范围内没有可继续说明资金流向的流水，可扩大查找时间" :image-size="60"/>
    </section>
  </el-dialog>
</template>

<script setup lang="ts">
import { transactionStatusLabel as statusLabel } from '../utils/labels'
import { computed, defineComponent, h, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { addFlowRequestAccount, fetchFlowRequestAccounts, fetchOriginalFileInfo, fetchTransactionEvidence, openOriginalFile, traceInflow, traceMultiLevel, traceOutflow } from '../api/projects'
import type { FlowRequestAccount, FlowRequestAccountPayload, MultiFlowPath, MultiFlowTraceResult, TransactionEvidenceLocation, TransactionPreview } from '../types/project'
import { apiErrorText, formatMoney } from '../utils/display'
import { normalizeAccountNumber } from '../utils/accountScope'

const props=defineProps<{modelValue:boolean;projectId:string;transaction:TransactionPreview|null}>()
defineEmits<{(e:'update:modelValue',value:boolean):void}>()
const router=useRouter()
const traceVisible=ref(false),traceLoading=ref(false),openingSourceFileId=ref(''),windowDays=ref(3),maxDepth=ref(3)
const source=ref<any>(null),destination=ref<any>(null)
const requestLoading=ref(false),requestAccounts=ref<FlowRequestAccount[]>([])
const drillLoading=ref(false),drillTarget=ref<any|null>(null),drillDirection=ref<'source'|'destination'>('destination'),drillResult=ref<MultiFlowTraceResult|null>(null)
const resolvedFilename=ref('')
const loadedEvidenceLocations=ref<TransactionEvidenceLocation[]>([])
const windowOptions=[{label:'24小时',value:1},{label:'3天',value:3},{label:'7天',value:7},{label:'30天',value:30}]
const depthOptions=[{label:'1层',value:2},{label:'2层',value:3},{label:'3层',value:4},{label:'4层',value:5}]
const isIncome=computed(()=>Number(props.transaction?.income_amount||0)>0)
const isExpense=computed(()=>Number(props.transaction?.expense_amount||0)>0)
const traceable=computed(()=>isIncome.value||isExpense.value)
const sourceFilename=computed(()=>resolvedFilename.value||String((props.transaction as any)?.source_filename||props.transaction?.source_file_id||'-'))
const evidenceLocations=computed<TransactionEvidenceLocation[]>(()=>loadedEvidenceLocations.value.length?loadedEvidenceLocations.value:[{source_file_id:String(props.transaction?.source_file_id||''),source_page:props.transaction?.source_page,source_row:props.transaction?.source_row,original_filename:sourceFilename.value,is_analysis_primary:true,match_basis:'当前用于统计和分析的主记录',match_confidence:1}])
const comparison=computed(()=>props.transaction?[{field:'对方户名',original:props.transaction.original_counterparty_name||props.transaction.counterparty_name||'-',standard:props.transaction.counterparty_name||'-'},{field:'对方账号',original:props.transaction.original_counterparty_account||props.transaction.counterparty_account||'-',standard:props.transaction.counterparty_account||'-'},{field:'对方开户行',original:props.transaction.original_counterparty_bank||props.transaction.counterparty_bank||'-',standard:props.transaction.counterparty_bank||'-'}]:[])
const directCounterparty=computed(()=>({transaction_id:props.transaction?.transaction_id,counterparty_name:props.transaction?.counterparty_name,counterparty_account:props.transaction?.counterparty_account,counterparty_card_number:props.transaction?.counterparty_card_number,counterparty_bank:props.transaction?.counterparty_bank,transaction_date:props.transaction?.transaction_date,attributed_amount:isIncome.value?props.transaction?.income_amount:props.transaction?.expense_amount,counterparty_imported:isIncome.value?destination.value?.direct_counterparty_imported:source.value?.direct_counterparty_imported,counterparty_imported_match:isIncome.value?destination.value?.direct_counterparty_imported_match:source.value?.direct_counterparty_imported_match,account_field_conflict:isIncome.value?destination.value?.direct_counterparty_account_conflict:source.value?.direct_counterparty_account_conflict}))
const sourceItems=computed(()=>source.value?.inflows||[])
const destinationItems=computed(()=>destination.value?.outflows||[])
const pendingRequestCount=computed(()=>requestAccounts.value.filter(item=>item.status==='pending'||item.status==='obtained').length)
const drillPaths=computed(()=>drillResult.value?.paths?.filter(path=>path.level>1)||[])
const traceAmount=computed(()=>Math.max(Number(props.transaction?.income_amount||0),Number(props.transaction?.expense_amount||0)))
const sourceCardCount=computed(()=>(isIncome.value?1:0)+sourceItems.value.length)
const destinationCardCount=computed(()=>(isExpense.value?1:0)+destinationItems.value.length)

function money(v:any){return formatMoney(v)}
function counterpartyReference(item:any){return item?.counterparty_account||item?.counterparty_card_number||''}
function isRequested(account:any){const number=normalizeAccountNumber(account);return !!number&&requestAccounts.value.some(item=>normalizeAccountNumber(item.account_number)===number&&item.status!=='excluded'&&item.status!=='imported')}
function pathRecord(path:MultiFlowPath){return (path.outflow||path.inflow||{}) as any}
function conflictWarning(){ElMessage.warning('对方账号与银行卡号分别对应项目中的不同账户，请先核对原始流水，暂不能继续追踪或加入待调取清单')}
function pathAction(path:MultiFlowPath){if(path.account_field_conflict)return '账号信息冲突，先核对';if(path.next_account_tracked)return '已在项目中，继续追踪';return isRequested(counterpartyReference(pathRecord(path)))?'已加入待调取':'加入待调取'}

async function openTrace(){traceVisible.value=true;closeDrill();await Promise.all([loadRequests(),runTrace()])}
async function runTrace(){
  if(!props.transaction?.transaction_id)return
  traceLoading.value=true;source.value=null;destination.value=null;closeDrill()
  try{
    const jobs:Promise<void>[]=[]
    if(isExpense.value)jobs.push(traceInflow(props.projectId,props.transaction.transaction_id,windowDays.value).then(value=>{source.value=value}))
    if(isIncome.value)jobs.push(traceOutflow(props.projectId,props.transaction.transaction_id,windowDays.value).then(value=>{destination.value=value}))
    await Promise.all(jobs)
  }catch(error){ElMessage.error(apiErrorText(error,'资金来源和去向加载失败'))}finally{traceLoading.value=false}
}
async function loadRequests(){if(!props.projectId)return;requestLoading.value=true;try{requestAccounts.value=await fetchFlowRequestAccounts(props.projectId)}catch(error){ElMessage.error(apiErrorText(error,'待调取清单加载失败'))}finally{requestLoading.value=false}}
function requestPayload(item:any,direction:'source'|'destination',reason?:string):FlowRequestAccountPayload{return{account_number:counterpartyReference(item),account_name:item.counterparty_name||'',bank_name:item.counterparty_bank||'',trace_direction:direction,reason:reason||`${direction==='source'?'付款方':'收款方'}账户流水未导入当前项目，资金路径在此中断`,source_transaction_id:item.transaction_id||''}}
async function addRequest(payload:FlowRequestAccountPayload){try{await addFlowRequestAccount(props.projectId,payload);ElMessage.success('已加入待调取流水清单');await loadRequests()}catch(error){const detail=apiErrorText(error,'加入待调取清单失败');if(detail.includes('已经在当前项目中')){ElMessage.info(detail);await runTrace()}else ElMessage.warning(detail)}}
async function drillTrace(payload:{item:any;direction:'source'|'destination';imported?:boolean}){
  const {item,direction}=payload
  if(item.account_field_conflict){conflictWarning();return}
  if(!counterpartyReference(item)){ElMessage.warning('该条流水缺少对方账号或银行卡号，暂时无法继续追踪');return}
  if(!payload.imported){await addRequest(requestPayload(item,direction));return}
  drillTarget.value=item;drillDirection.value=direction;drillResult.value=null;drillLoading.value=true
  try{drillResult.value=await traceMultiLevel(props.projectId,item.transaction_id,windowDays.value,maxDepth.value,direction)}catch(error){ElMessage.error(apiErrorText(error,'下一级资金追踪失败'))}finally{drillLoading.value=false}
}
async function drillPath(path:MultiFlowPath){const item=pathRecord(path);if(path.account_field_conflict||item.account_field_conflict){conflictWarning();return}if(!path.next_account_tracked){await addRequest(requestPayload(item,drillDirection.value,path.stop_reason||'该账户流水未导入当前项目'));return}await drillTrace({item,direction:drillDirection.value,imported:true})}
function closeDrill(){drillTarget.value=null;drillResult.value=null;drillLoading.value=false}
function openRequestPage(){traceVisible.value=false;router.push({path:'/flow-requests',query:{project_id:props.projectId}})}
async function openOriginal(location:TransactionEvidenceLocation){if(!location.source_file_id)return;openingSourceFileId.value=location.source_file_id;try{const result=await openOriginalFile(props.projectId,location.source_file_id);ElMessage.success(`已打开：${result.original_filename}`)}catch(error){ElMessage.error(apiErrorText(error,'原始文件打开失败'))}finally{openingSourceFileId.value=''}}

const TraceItem=defineComponent({
  props:{item:{type:Object,required:true},direction:{type:String as()=> 'source'|'destination',required:true},direct:Boolean,requested:Boolean},emits:['drill'],
  setup(itemProps,{emit}){return()=>{const item=itemProps.item as any;const imported=Boolean(item.counterparty_imported);const conflict=Boolean(item.account_field_conflict);const match=item.counterparty_imported_match as any;const account=String(counterpartyReference(item));const matchedAccount=String(match?.matched_account_number||'');const aliasMatched=Boolean(imported&&matchedAccount&&normalizeAccountNumber(matchedAccount)!==normalizeAccountNumber(account));const action=conflict?'账号信息冲突，先核对':!account?'缺少账号':itemProps.requested?'已加入待调取':imported?(aliasMatched?'已在项目中（关联账号）':'已在项目中，继续追踪'):'加入待调取';const activate=()=>emit('drill',{item,direction:itemProps.direction,imported});return h('div',{class:['trace-row',{direct:itemProps.direct,untracked:!imported&&!conflict,requested:itemProps.requested,imported,conflict}],role:'button',tabindex:0,'aria-label':`${item.counterparty_name||'未识别对象'}，${action}`,onClick:activate,onKeydown:(event:KeyboardEvent)=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();activate()}}},[
    h('div',{class:'trace-identity'},[h('b',String(item.counterparty_name||(itemProps.direction==='source'?'付款方未识别':'收款方未识别'))),h('small',account||'账号未识别'),aliasMatched?h('small',{class:'trace-match'},`已关联项目账号：${matchedAccount}`):null,item.counterparty_bank?h('small',{class:'trace-bank'},String(item.counterparty_bank)):null]),
    h('strong',{class:'trace-amount'},money(item.attributed_amount||item.income_amount||item.expense_amount)),h('em',{class:['trace-action',{requested:itemProps.requested,conflict}]},[action,h('span',{class:'trace-chevron'},'›')]),
  ])}}
})

watch(()=>[props.projectId,props.transaction?.transaction_id,props.transaction?.source_file_id] as const,async([projectId,transactionId,sourceFileId])=>{resolvedFilename.value='';loadedEvidenceLocations.value=[];if(!projectId||!sourceFileId)return;try{resolvedFilename.value=(await fetchOriginalFileInfo(projectId,sourceFileId)).original_filename}catch{}if(transactionId){try{loadedEvidenceLocations.value=(await fetchTransactionEvidence(projectId,transactionId)).locations}catch{}}},{immediate:true})
</script>

<style scoped>
.detail-heading,.trace-entry{display:flex;align-items:center;justify-content:space-between;gap:14px}.trace-entry{margin-top:14px;padding:12px;border:1px solid #d7e4f1;background:#f5f9fe}.trace-entry span{display:block;margin-top:4px;color:#718096;font-size:12px}.income{color:#16845b}.expense{color:#c8504c}.trace-overview{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(180px,.55fr) minmax(240px,.8fr);margin-bottom:12px;border:1px solid #d8e2ed;background:#fff}.trace-overview>div{min-width:0;padding:12px 14px;border-right:1px solid #e1e8f0}.trace-overview>div:last-child{border-right:0}.trace-overview span,.trace-overview small{display:block;color:#748297;font-size:12px}.trace-overview strong{display:block;margin-top:4px;color:#213b5b;overflow-wrap:anywhere}.trace-overview small{margin-top:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.overview-metric strong{font-size:17px}.trace-toolbar{display:flex;align-items:center;gap:18px;padding:9px 12px;margin-bottom:10px;background:#f7f9fc;border:1px solid #e0e7ef}.trace-toolbar>div{display:flex;align-items:center;gap:8px}.trace-toolbar>div>span{color:#64758b;font-size:12px;white-space:nowrap}.trace-toolbar>.el-button{margin-left:auto}.trace-notice{margin-bottom:10px}.trace-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.trace-grid>section{min-height:250px;padding:12px;border:1px solid #dce5ef;background:#fff}.trace-section-title{display:flex;align-items:flex-start;justify-content:space-between;padding-bottom:9px;border-bottom:1px solid #e3eaf2}.trace-section-title h4{margin:0 0 3px}.trace-section-title small{color:#748399}.trace-row{display:grid;grid-template-columns:minmax(0,1fr) auto 108px;align-items:center;gap:12px;padding:12px 10px;border-bottom:1px solid #e5ebf2;cursor:pointer;transition:background-color .15s,border-color .15s}.trace-row:hover,.trace-row:focus-visible{background:#eef6ff;outline:0;box-shadow:inset 0 0 0 1px #9fc3e8}.trace-row.direct{margin-top:8px;background:#f4f8fd;border-left:3px solid #4c82bd}.trace-row.untracked{border-left-color:#c79036}.trace-row.requested{background:#fff9ef}.trace-identity{min-width:0}.trace-identity b,.trace-identity small{display:block;overflow-wrap:anywhere}.trace-identity b{color:#273e5a}.trace-identity small{margin-top:3px;color:#718096}.trace-bank{color:#8b97a7!important;font-size:11px}.trace-amount{color:#293f5a;white-space:nowrap}.trace-action{display:flex;align-items:center;justify-content:flex-end;gap:5px;color:#2874bb;font-size:12px;font-style:normal;text-align:right}.trace-action.requested{color:#9a6a1e}.trace-chevron{font-size:18px;line-height:1}.drill-panel{margin-top:12px;border:1px solid #cfdceb;background:#f8fbfe;min-height:120px}.drill-head{display:flex;justify-content:space-between;align-items:center;padding:11px 14px;border-bottom:1px solid #dce5ef;background:#eef5fc}.drill-head span,.drill-head strong,.drill-head small{display:block}.drill-head span{color:#65768b;font-size:12px}.drill-head strong{margin-top:3px;color:#203d60}.drill-head small{margin-top:3px;color:#738299}.drill-paths{padding:0 12px}.drill-path{display:grid;grid-template-columns:65px minmax(0,1fr) auto 105px;align-items:center;gap:12px;padding:12px 6px;border-bottom:1px solid #e0e8f0;cursor:pointer}.drill-path.untracked{background:#fffaf2}.drill-path:hover,.drill-path:focus-visible{background:#fff;outline:0}.path-main{min-width:0}.path-main>b{display:block;color:#263f5f}.path-main em{display:block;margin-top:5px;color:#a56b24;font-size:12px;font-style:normal}.account-chain{display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:5px}.account-chain span{max-width:100%;padding:2px 5px;background:#eef2f6;color:#617187;font-size:11px;overflow-wrap:anywhere}.account-chain i{color:#9aa6b5;font-style:normal}.level-badge{color:#346fa9;background:#e5f0fb;padding:4px 6px;text-align:center}.path-amount{white-space:nowrap;color:#2a425f}.path-action{color:#2874bb;font-size:12px;text-align:right}.evidence-section-title{display:flex;align-items:center;justify-content:space-between;gap:12px}.evidence-section-title h4{margin-bottom:8px}.evidence-location-list{border:1px solid #dce5ef}.evidence-location-card{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:11px 12px;border-bottom:1px solid #e5ebf2}.evidence-location-card:last-child{border-bottom:0}.evidence-location-card span,.evidence-location-card small{display:block;margin-top:4px;color:#75869a}.evidence-location-card small{font-size:11px}@media(max-width:1000px){.trace-overview{grid-template-columns:1fr 1fr}.overview-identity{grid-column:1/-1;border-bottom:1px solid #e1e8f0}.trace-overview>div:nth-child(2){border-left:0}.trace-grid{grid-template-columns:1fr}.trace-toolbar{align-items:flex-start;flex-wrap:wrap}.trace-toolbar>.el-button{margin-left:0}.drill-path{grid-template-columns:58px minmax(0,1fr)}.path-amount,.path-action{grid-column:2;text-align:left}}
.trace-row{grid-template-columns:minmax(0,1fr) auto 132px}.trace-row.imported{border-left:3px solid #3c8f68}.trace-match{color:#27805b!important}.trace-action{line-height:1.35}
.trace-row.conflict,.drill-path.conflict{border-left:3px solid #c94f4f;background:#fff5f5}.trace-action.conflict,.path-action.conflict{color:#b33e3e}
</style>

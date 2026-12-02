<template>
  <div class="section flow-page">
    <div class="header"><div><h2>资金链追踪</h2><p class="muted">按单个银行账户追踪资金来源与后续去向。</p></div><el-button :disabled="!accountNumber" @click="loadTransactions">刷新</el-button></div>
    <el-alert title="追踪仅覆盖当前项目已导入账户和流水；未导入账户、窗口外交易及现金实际用途属于分析盲区。" type="warning" show-icon :closable="false" class="notice" />

    <div class="control-band">
      <el-form inline label-width="72px">
        <el-form-item label="项目"><el-select v-model="projectId" filterable @change="loadAccounts"><el-option v-for="item in projects" :key="item.id" :label="`${item.project_name}（${item.project_code}）`" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="银行账户"><el-select v-model="accountNumber" filterable placeholder="选择要追踪的账户" @change="loadTransactions"><el-option v-for="item in accounts" :key="item.account_number" :label="`${item.account_name || '未识别户名'} · ${item.account_number} · ${item.account_type_label || '类型待确认'}（${item.transaction_count}笔）`" :value="item.account_number" /></el-select></el-form-item>
        <el-form-item label="时间窗口"><el-segmented v-model="windowDays" :options="windowOptions" /></el-form-item>
        <el-form-item label="起点金额"><el-input-number v-model="minAmount" :min="0" :step="1000" controls-position="right" @change="loadTransactions" /><span class="unit">元以上</span></el-form-item>
        <el-form-item v-if="mode==='destination'" label="追踪层级"><el-segmented v-model="maxDepth" :options="[2,3,4,5]" /></el-form-item>
      </el-form>
    </div>

    <el-segmented v-model="mode" :options="modeOptions" size="large" class="mode-switch" @change="changeMode" />
    <div class="workspace">
      <aside class="transaction-pane">
        <div class="pane-title"><div><h3>{{ mode==='source' ? '选择要反查的支出' : '选择要追踪的入账' }}</h3><small>当前账户共 {{ transactions.length }} 笔可追踪交易</small></div></div>
        <el-table :data="transactions" height="600" highlight-current-row v-loading="loading" @row-click="selectTransaction">
          <el-table-column prop="transaction_date" label="日期" width="108" />
          <el-table-column :prop="mode==='source'?'expense_amount':'income_amount'" :label="mode==='source'?'支出金额':'入账金额'" width="118" />
          <el-table-column prop="counterparty_name" :label="mode==='source'?'收款方':'付款方'" min-width="130" show-overflow-tooltip />
          <el-table-column prop="public_fund_tags" label="资金性质" width="105"><template #default="{row}"><el-tag v-if="row.public_fund_tags?.length" type="warning" size="small">专项/集体</el-tag><span v-else>-</span></template></el-table-column>
        </el-table>
      </aside>

      <main class="result-pane">
        <el-empty v-if="!sourceResult && !destinationResult" :description="mode==='source'?'选择一笔支出，查看资金可能来源':'选择一笔入账，查看资金后续去向'" />

        <template v-if="sourceResult">
          <div class="result-head"><div><span class="direction source">来源追踪</span><h3>{{ sourceResult.target_transaction.counterparty_name || '未识别收款方' }}</h3><p>目标支出 {{ money(sourceResult.target_amount) }}</p></div><div class="coverage"><strong>{{ percent(sourceResult.covered_ratio) }}</strong><span>已找到可能来源</span></div></div>
          <el-alert v-if="sourceResult.public_fund_tags.length" :title="`发现明确的专项或集体资金信息：${sourceResult.public_fund_tags.join('、')}。请对照拨付文件、审批手续和实际用途核对。`" type="warning" show-icon :closable="false" />
          <div class="metrics"><Metric label="这笔支出" :value="money(sourceResult.target_amount)"/><Metric label="可能来自这些入账" :value="money(sourceResult.attributed_amount)"/><Metric label="还没找到来源" :value="money(sourceResult.unallocated_amount)"/></div>
          <div class="path-list"><div v-for="item in sourceResult.inflows" :key="item.transaction_id" class="path-row"><div class="node external"><b>{{ item.counterparty_name || '未识别来源' }}</b><small>{{ item.counterparty_account || '账号未识别' }}</small></div><div class="arrow"><span>{{ money(item.attributed_amount) }}</span><i>→</i><small>{{ item.transaction_date }}</small></div><div class="node account"><b>{{ selectedAccount?.account_name }}</b><small>{{ accountNumber }}</small></div><el-tag v-if="item.public_fund_tags?.length" type="warning">专项/集体资金</el-tag></div></div>
          <el-alert :title="sourceResult.attribution_notice" type="info" :closable="false" />
        </template>

        <template v-if="destinationResult">
          <div class="result-head"><div><span class="direction destination">去向追踪</span><h3>{{ destinationResult.source_transaction.counterparty_name || '未识别付款方' }} → {{ selectedAccount?.account_name }}</h3><p>起点入账 {{ money(destinationResult.source_amount) }}</p></div><div class="coverage"><strong>{{ percent(destinationResult.covered_ratio) }}</strong><span>窗口内转出</span></div></div>
          <div class="metrics"><Metric label="这笔入账" :value="money(destinationResult.source_amount)"/><Metric label="这段时间总转出" :value="money(destinationResult.covered_amount)"/><Metric label="可能流向这些交易" :value="money(destinationResult.attributed_amount)"/></div>
          <div class="path-list"><div v-for="item in destinationResult.outflows" :key="item.transaction_id" class="path-row"><div class="node account"><b>{{ selectedAccount?.account_name }}</b><small>{{ accountNumber }}</small></div><div class="arrow"><span>{{ money(item.attributed_amount) }}</span><i>→</i><small>{{ item.transaction_date }}</small></div><div class="node external"><b>{{ item.counterparty_name || '未识别去向' }}</b><small>{{ item.counterparty_account || '账号未识别' }}</small></div></div></div>
          <div class="multi-bar"><el-button type="primary" plain :loading="multiLoading" @click="runMultiTrace">展开多层去向</el-button><span v-if="multiResult">已发现 {{ multiResult.paths.length }} 条路径<span v-if="multiResult.cycles?.length">，{{ multiResult.cycles.length }} 条疑似回流</span></span></div>
          <div v-if="multiResult" class="multi-path"><div v-for="item in multiResult.paths.slice(0,100)" :key="item.transaction_ids.join('-')"><el-tag size="small">第{{ item.level }}层</el-tag><span>{{ item.account_chain.join(' → ') }}</span><b>{{ money(item.amount) }}</b></div></div>
          <el-alert :title="destinationResult.attribution_notice" type="info" :closable="false" />
        </template>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, defineComponent, h, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchFlowAccountTransactions, fetchProjects, fetchTransactionAccounts, traceInflow, traceMultiLevel, traceOutflow } from '../../api/projects'
import type { FlowTraceResult, MultiFlowTraceResult, Project, SourceTraceResult, TransactionAccount, TransactionPreview } from '../../types/project'
import { apiErrorText, formatAmount as money } from '../../utils/display'

const projects=ref<Project[]>([]), accounts=ref<TransactionAccount[]>([]), transactions=ref<TransactionPreview[]>([])
const projectId=ref(''), accountNumber=ref(''), mode=ref<'source'|'destination'>('destination'), windowDays=ref(3), maxDepth=ref(3), minAmount=ref(1000)
const loading=ref(false), multiLoading=ref(false), selected=ref<TransactionPreview|null>(null)
const sourceResult=ref<SourceTraceResult|null>(null), destinationResult=ref<FlowTraceResult|null>(null), multiResult=ref<MultiFlowTraceResult|null>(null)
const windowOptions=[{label:'24小时',value:1},{label:'3天',value:3},{label:'7天',value:7},{label:'30天',value:30}]
const modeOptions=[{label:'来源追踪',value:'source'},{label:'去向追踪',value:'destination'}]
const selectedAccount=computed(()=>accounts.value.find(item=>item.account_number===accountNumber.value))
const Metric=defineComponent({props:{label:String,value:String},setup:p=>()=>h('div',{class:'metric'},[h('span',p.label),h('strong',p.value)])})

async function loadProjects(){projects.value=await fetchProjects();projectId.value=projects.value[0]?.id||'';await loadAccounts()}
async function loadAccounts(){accounts.value=projectId.value?await fetchTransactionAccounts(projectId.value):[];accountNumber.value=accounts.value[0]?.account_number||'';await loadTransactions()}
async function loadTransactions(){if(!projectId.value||!accountNumber.value)return;loading.value=true;clearResult();try{transactions.value=await fetchFlowAccountTransactions(projectId.value,accountNumber.value,mode.value,minAmount.value)}catch(e){showError(e,'加载账户交易失败')}finally{loading.value=false}}
function changeMode(){loadTransactions()}
function clearResult(){sourceResult.value=null;destinationResult.value=null;multiResult.value=null;selected.value=null}
async function selectTransaction(row:TransactionPreview){selected.value=row;multiResult.value=null;try{if(mode.value==='source'){sourceResult.value=await traceInflow(projectId.value,row.transaction_id,windowDays.value);destinationResult.value=null}else{destinationResult.value=await traceOutflow(projectId.value,row.transaction_id,windowDays.value);sourceResult.value=null}}catch(e){showError(e,'资金追踪失败')}}
async function runMultiTrace(){if(!selected.value)return;multiLoading.value=true;try{multiResult.value=await traceMultiLevel(projectId.value,selected.value.transaction_id,windowDays.value,maxDepth.value)}catch(e){showError(e,'多层追踪失败')}finally{multiLoading.value=false}}
function percent(v:number){return `${(v*100).toFixed(1)}%`}
function showError(e:unknown,text:string){ElMessage.error(apiErrorText(e,text))}
onMounted(loadProjects)
</script>

<style scoped>
.header{display:flex;justify-content:space-between;align-items:flex-start}.header h2{margin:0 0 8px}.notice{margin:14px 0}.control-band{padding:13px 16px;background:light-dark(#f7f9fc, var(--app-surface));border:1px solid light-dark(#e1e8f2, var(--app-border))}.control-band .el-form-item{margin-bottom:0}.control-band .el-select{width:290px}.control-band .el-input-number{width:145px}.unit{margin-left:7px;color:light-dark(#718096, var(--app-muted))}.mode-switch{margin:16px 0}.workspace{display:grid;grid-template-columns:minmax(430px,.8fr) minmax(560px,1.2fr);border:1px solid light-dark(#dfe6ef, var(--app-border));min-height:650px}.transaction-pane{border-right:1px solid light-dark(#dfe6ef, var(--app-border))}.pane-title{padding:15px 16px;border-bottom:1px solid light-dark(#e8edf4, var(--app-border))}.pane-title h3{margin:0 0 4px}.pane-title small{color:light-dark(#7b8798, var(--app-muted))}.result-pane{padding:18px;overflow:auto;max-height:760px}.result-head{display:flex;justify-content:space-between;align-items:center;padding-bottom:16px;border-bottom:1px solid light-dark(#e7ecf3, var(--app-border))}.result-head h3{margin:8px 0 4px}.result-head p{margin:0;color:light-dark(#68778c, var(--app-muted))}.direction{font-size:12px;padding:4px 8px;border-radius:4px}.direction.source{background:light-dark(#e9f7f1, var(--app-success-soft));color:light-dark(#16845b, var(--app-positive))}.direction.destination{background:light-dark(#eaf3ff, var(--app-surface));color:light-dark(#1769c2, var(--app-link))}.coverage{text-align:right}.coverage strong{display:block;font-size:27px;color:light-dark(#1769c2, var(--app-link))}.coverage span{font-size:12px;color:light-dark(#7b8798, var(--app-muted))}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:15px 0}.metric{padding:12px;border:1px solid light-dark(#dfe7f1, var(--app-border));background:light-dark(#fafcff, var(--app-surface))}.metric span{display:block;color:light-dark(#78869a, var(--app-muted));font-size:12px;margin-bottom:5px}.metric strong{font-size:18px;color:light-dark(#213b61, var(--app-link))}.path-list{display:flex;flex-direction:column;gap:9px;margin:14px 0}.path-row{display:grid;grid-template-columns:minmax(145px,1fr) 130px minmax(145px,1fr) auto;align-items:center;gap:10px;padding:11px;border:1px solid light-dark(#e1e7ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.node{padding:9px;border-left:3px solid light-dark(#8da9cb, var(--app-link));background:light-dark(#f7f9fc, var(--app-surface))}.node.account{border-color:light-dark(#2374d8, var(--app-link))}.node.external{border-color:light-dark(#37a779, var(--app-positive))}.node b,.node small{display:block}.node small{margin-top:4px;color:light-dark(#8190a3, var(--app-muted))}.arrow{text-align:center;color:light-dark(#1769c2, var(--app-link))}.arrow span,.arrow small{display:block}.arrow i{display:block;font-size:25px;font-style:normal;line-height:20px}.arrow small{color:light-dark(#8795a7, var(--app-muted))}.multi-bar{display:flex;align-items:center;gap:14px;margin:15px 0}.multi-path{border-top:1px solid light-dark(#e5eaf1, var(--app-border));margin-bottom:15px}.multi-path>div{display:grid;grid-template-columns:65px 1fr 120px;gap:8px;padding:9px;border-bottom:1px solid light-dark(#edf1f6, var(--app-border))}.multi-path b{text-align:right}.el-alert+.metrics{margin-top:14px}@media(max-width:1100px){.workspace{grid-template-columns:1fr}.transaction-pane{border-right:0;border-bottom:1px solid light-dark(#dfe6ef, var(--app-border))}}
</style>

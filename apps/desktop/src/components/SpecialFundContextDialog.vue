<template>
  <el-dialog v-model="visible" title="专项资金项目背景" width="min(1180px, 94vw)" destroy-on-close @open="loadData">
    <div class="context-intro">确认资金是什么、从哪里拨付、限定用于什么事项。资料不完整时系统只提示需要补充，不会把流水文字当成完整事实。</div>
    <div class="context-workspace" v-loading="loading">
      <aside>
        <div class="list-head"><div><strong>已建项目</strong><span>{{ contexts.length }} 项</span></div><el-button type="primary" plain @click="newContext">新增</el-button></div>
        <button v-for="item in contexts" :key="item.id" class="context-item" :class="{active:item.id===form.id}" @click="selectContext(item)">
          <strong>{{ item.fund_program_name }}</strong>
          <span>{{ fundTypeLabel(item.fund_type) }}</span>
          <small>{{ item.project_name || item.allocation_batch_id || '项目或批次待补充' }}</small>
          <el-tag size="small" :type="contextReady(item)?'success':'warning'">{{ contextReady(item)?'资料可用':'资料不足' }}</el-tag>
        </button>
        <el-empty v-if="!contexts.length" description="尚未建立专项资金项目" :image-size="72" />
        <div v-if="candidateSuggestions.length" class="candidate-list">
          <div class="candidate-head"><strong>流水识别候选</strong><span>点击后生成待核对草稿</span></div>
          <button v-for="item in candidateSuggestions" :key="item.context_key" class="candidate-item" @click="useSuggestion(item)">
            <strong>{{ item.name }}</strong>
            <span>{{ fundTypeLabel(item.suggested_fund_type) }} · {{ item.transaction_count }} 笔</span>
            <small>流水汇总 {{ money(item.total_amount) }} 元，仅用于帮助建档</small>
          </button>
        </div>
      </aside>
      <main>
        <div class="form-head"><div><strong>{{ form.id?'修改项目':'新增项目' }}</strong><span>带 * 的项目是运行深度分析的基础</span></div><el-button v-if="form.id" type="danger" plain @click="removeCurrent">删除</el-button></div>
        <el-form label-position="top" class="context-form">
          <div class="form-section wide"><strong>项目与政策</strong><span>先确认资金项目、政策依据和具体事项。</span></div>
          <el-form-item label="专项资金项目名称 *"><el-input v-model="form.fund_program_name" placeholder="例如：2025年农村公路建设专项资金" /></el-form-item>
          <el-form-item label="专项资金项目编号"><el-input v-model="form.fund_program_id" clearable /></el-form-item>
          <el-form-item label="资金类型 *"><el-select v-model="form.fund_type" filterable><el-option v-for="item in fundTypes" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
          <el-form-item label="政策或文件文号"><el-input v-model="form.fund_policy_id" placeholder="例如：黔财农〔2025〕8号" clearable /></el-form-item>
          <el-form-item label="政策版本"><el-input v-model="form.fund_policy_version" placeholder="发布日期或版本号" clearable /></el-form-item>
          <el-form-item label="资金来源"><el-input v-model="form.fund_source" placeholder="例如：县财政局、上级专项拨款" /></el-form-item>
          <el-form-item label="关联项目"><el-input v-model="form.project_name" placeholder="工程、补助或具体事项名称" /></el-form-item>
          <el-form-item label="关联项目编号"><el-input v-model="form.fund_project_id" clearable /></el-form-item>
          <el-form-item label="申请编号"><el-input v-model="form.application_id" clearable /></el-form-item>
          <el-form-item label="政策、拨付及审批材料编号" class="wide"><el-select v-model="form.source_document_ids" multiple filterable allow-create default-first-option clearable placeholder="输入材料编号后回车，可添加多个" /></el-form-item>

          <div class="form-section wide"><strong>拨付与账户</strong><span>金额、日期和账户是系统自动关联流水的主要依据。</span></div>
          <el-form-item label="拨付批次"><el-input v-model="form.allocation_batch_id" placeholder="批次号或文件文号" /></el-form-item>
          <el-form-item label="拨付日期"><el-date-picker v-model="form.allocation_date" type="date" value-format="YYYY-MM-DD" clearable /></el-form-item>
          <el-form-item label="计划拨付金额"><el-input-number v-model="form.allocation_amount" :min="0" :precision="2" :controls="false" /></el-form-item>
          <el-form-item label="实际支付金额"><el-input-number v-model="form.paid_amount" :min="0" :precision="2" :controls="false" /></el-form-item>
          <el-form-item label="实际支付日期"><el-date-picker v-model="form.payment_date" type="date" value-format="YYYY-MM-DD" clearable /></el-form-item>
          <el-form-item label="拨款账户"><el-select v-model="form.disbursement_account_id" filterable clearable><el-option v-for="item in accounts" :key="item.account_id||item.account_number" :label="accountLabel(item)" :value="item.account_id||item.account_number" /></el-select></el-form-item>
          <el-form-item label="收款账户"><el-select v-model="form.receiving_account_id" filterable clearable><el-option v-for="item in accounts" :key="item.account_id||item.account_number" :label="accountLabel(item)" :value="item.account_id||item.account_number" /></el-select></el-form-item>

          <div class="form-section wide"><strong>受益对象与履行手续</strong><span>资格、合同、发票和验收用于核对资金是否有正常依据。</span></div>
          <el-form-item label="受益人员"><el-select v-model="form.beneficiary_person_id" filterable clearable><el-option v-for="item in people" :key="item.person_id" :label="item.person_name" :value="item.person_id" /></el-select></el-form-item>
          <el-form-item label="受益单位"><el-select v-model="form.beneficiary_company_id" filterable clearable><el-option v-for="item in companies" :key="item.id" :label="item.company_name" :value="item.id" /></el-select></el-form-item>
          <el-form-item label="受益资格"><el-input v-model="form.beneficiary_qualification" placeholder="资格条件及核验结论" clearable /></el-form-item>
          <el-form-item label="合同编号"><el-input v-model="form.contract_id" clearable /></el-form-item>
          <el-form-item label="验收事项或验收单号"><el-input v-model="form.acceptance_event_id" clearable /></el-form-item>
          <el-form-item label="发票编号"><el-select v-model="form.invoice_ids" multiple filterable allow-create default-first-option clearable placeholder="输入发票编号后回车" /></el-form-item>
          <el-form-item label="资金用途" class="wide"><el-input v-model="form.fund_purpose" type="textarea" :rows="2" placeholder="政策或拨付文件明确的用途" /></el-form-item>
          <el-form-item label="禁止或限制用途" class="wide"><el-input v-model="form.restricted_use" type="textarea" :rows="2" placeholder="例如：不得用于日常开支、不得转入个人账户" /></el-form-item>
          <el-form-item label="审核人员"><el-select v-model="form.reviewer_ids" multiple filterable clearable><el-option v-for="item in people" :key="item.person_id" :label="item.person_name" :value="item.person_id" /></el-select></el-form-item>
          <el-form-item label="审批人员"><el-select v-model="form.approver_ids" multiple filterable clearable><el-option v-for="item in people" :key="item.person_id" :label="item.person_name" :value="item.person_id" /></el-select></el-form-item>
          <el-form-item label="经办人员"><el-select v-model="form.handler_ids" multiple filterable clearable><el-option v-for="item in people" :key="item.person_id" :label="item.person_name" :value="item.person_id" /></el-select></el-form-item>
          <el-form-item label="系统核对的资料完整度" class="wide"><div class="completeness"><el-progress :percentage="completenessPercent" :stroke-width="10" /><div class="check-list"><span v-for="item in completenessChecks" :key="item.label" :class="{done:item.complete}">{{ item.complete?'已具备':'待补充' }} · {{ item.label }}</span></div></div></el-form-item>
          <el-form-item label="核实状态"><el-segmented v-model="form.verification_status" :options="verificationOptions" /></el-form-item>
        </el-form>
      </main>
    </div>
    <template #footer><el-button @click="visible=false">关闭</el-button><el-button type="primary" :loading="saving" @click="saveCurrent">保存专项资金背景</el-button></template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { deleteSpecialFundContext, fetchAccountSummaries, fetchEntities, fetchPersonSummaries, fetchSpecialFundContexts, saveSpecialFundContext } from '../api/projects'
import type { AccountSummary, SpecialFundContext } from '../types/project'

const props=withDefaults(defineProps<{modelValue:boolean;projectId:string;suggestions?:Array<Record<string,unknown>>}>(),{suggestions:()=>[]})
const emit=defineEmits<{(event:'update:modelValue',value:boolean):void;(event:'changed'):void}>()
const visible=computed({get:()=>props.modelValue,set:value=>emit('update:modelValue',value)})
const contexts=ref<SpecialFundContext[]>([]),accounts=ref<AccountSummary[]>([]),people=ref<any[]>([]),companies=ref<any[]>([]),loading=ref(false),saving=ref(false)
const emptyForm=():SpecialFundContext=>({fund_program_name:'',fund_program_id:'',fund_type:'',fund_policy_id:'',fund_policy_version:'',fund_source:'',fund_purpose:'',restricted_use:'',allocation_batch_id:'',allocation_amount:null,allocation_date:null,disbursement_account_id:null,receiving_account_id:null,beneficiary_person_id:null,beneficiary_company_id:null,beneficiary_qualification:'',application_id:'',approved_amount:null,paid_amount:null,payment_date:null,project_name:'',fund_project_id:'',acceptance_event_id:'',contract_id:'',invoice_ids:[],reviewer_ids:[],approver_ids:[],handler_ids:[],source_document_ids:[],data_completeness:0,calculated_data_completeness:0,verification_status:'pending'})
const form=reactive<SpecialFundContext>(emptyForm())
const completenessChecks=computed(()=>[
  {label:'项目基本信息',weight:.1,complete:Boolean(form.fund_program_name&&form.fund_type)},
  {label:'政策或拨付依据',weight:.15,complete:Boolean(form.fund_policy_id||form.source_document_ids?.length)},
  {label:'资金来源、用途和限制',weight:.15,complete:Boolean(form.fund_source&&form.fund_purpose&&form.restricted_use)},
  {label:'拨付批次、金额和日期',weight:.15,complete:Boolean(form.allocation_batch_id&&(form.paid_amount||form.allocation_amount)&&(form.payment_date||form.allocation_date))},
  {label:'拨款和收款账户',weight:.15,complete:Boolean(form.disbursement_account_id&&form.receiving_account_id)},
  {label:'受益对象和资格',weight:.1,complete:Boolean((form.beneficiary_person_id||form.beneficiary_company_id)&&form.beneficiary_qualification)},
  {label:'审核、审批或经办人员',weight:.1,complete:Boolean(form.reviewer_ids?.length||form.approver_ids?.length||form.handler_ids?.length)},
  {label:'合同、发票或验收材料',weight:.1,complete:Boolean(form.contract_id||form.invoice_ids?.length||form.acceptance_event_id)},
])
const completenessPercent=computed(()=>Math.round(completenessChecks.value.reduce((sum,item)=>sum+(item.complete?item.weight:0),0)*100))
const verificationOptions=[{label:'待核实',value:'pending'},{label:'已核实',value:'verified'},{label:'已排除',value:'excluded'}]
const fundTypes=[
  ['LAND_COMPENSATION','征地补偿资金'],['RELIEF_FUNDS','救济资金'],['DISASTER_RELIEF','救灾资金'],['SOCIAL_ASSISTANCE','社会救助资金'],['SUBSIDY_FUNDS','补贴资金'],['AGRICULTURAL_SUBSIDY','农业补贴'],['RURAL_REVITALIZATION','乡村振兴资金'],['POVERTY_ALLEVIATION','扶贫资金'],['PROJECT_CONSTRUCTION_FUNDS','工程建设资金'],['RESEARCH_FUNDS','科研经费'],['EDUCATION_FUNDS','教育资金'],['MEDICAL_FUNDS','医疗资金'],['SOCIAL_SECURITY_FUNDS','社会保障资金'],['STATE_ASSET_OPERATION_FUNDS','国有资产运营资金'],['SOE_PROJECT_FUNDS','国企项目资金'],['COLLECTIVE_FUNDS','集体资金'],['OTHER_SPECIAL_FUNDS','其他专项资金']
].map(([value,label])=>({value,label}))
type FundSuggestion={context_key:string;name:string;transaction_count:number;total_amount:number;suggested_fund_type:string;suggested_source:string}
const candidateSuggestions=computed<FundSuggestion[]>(()=>props.suggestions
  .filter(item=>item.context_level==='TRANSACTION_TEXT_ONLY'&&item.name)
  .map(item=>{
    const name=String(item.name||'').trim()
    return {context_key:String(item.context_key||name),name,transaction_count:Number(item.transaction_count||0),total_amount:Number(item.total_amount||0),suggested_fund_type:String(item.suggested_fund_type||suggestedFundType(name)),suggested_source:String(item.suggested_fund_source||(name.endsWith('转入')?name.slice(0,-2):''))}
  })
  .filter(item=>!contexts.value.some(context=>context.fund_program_name.includes(item.name))))
function fundTypeLabel(value:string){return fundTypes.find(item=>item.value===value)?.label||value}
function suggestedFundType(name:string){if(/征地|拆迁|补偿/.test(name))return'LAND_COMPENSATION';if(/扶贫/.test(name))return'POVERTY_ALLEVIATION';if(/乡村振兴/.test(name))return'RURAL_REVITALIZATION';if(/救助|低保/.test(name))return'SOCIAL_ASSISTANCE';if(/惠农|涉农/.test(name))return'AGRICULTURAL_SUBSIDY';if(/补贴|补助/.test(name))return'SUBSIDY_FUNDS';if(/村集体|集体资金/.test(name))return'COLLECTIVE_FUNDS';if(/采购/.test(name))return'PROJECT_CONSTRUCTION_FUNDS';return'OTHER_SPECIAL_FUNDS'}
function useSuggestion(item:FundSuggestion){assign({...emptyForm(),fund_program_name:`${item.name}（流水识别待核对）`,fund_type:item.suggested_fund_type,fund_source:item.suggested_source,verification_status:'pending'});ElMessage.info('已生成待核对草稿，请结合拨付文件、账户和审批材料补充后再保存')}
function money(value:number){return Number(value||0).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})}
function contextReady(item:SpecialFundContext){return item.verification_status==='verified'&&Number(item.data_completeness||0)>=.7}
function accountLabel(item:AccountSummary){return `${item.owner_name||item.account_name||'所有人待确认'} · ${item.account_number} · ${item.bank_name||'开户行待确认'}`}
function assign(value:SpecialFundContext){Object.assign(form,emptyForm(),JSON.parse(JSON.stringify(value)))}
function newContext(){assign(emptyForm())}
function selectContext(item:SpecialFundContext){assign(item)}
async function loadData(){if(!props.projectId)return;loading.value=true;try{const result=await Promise.all([fetchSpecialFundContexts(props.projectId),fetchAccountSummaries(props.projectId),fetchPersonSummaries(props.projectId),fetchEntities(props.projectId,'company')]);contexts.value=result[0];accounts.value=result[1];people.value=result[2];companies.value=result[3];if(contexts.value.length)selectContext(contexts.value[0]);else newContext()}catch{ElMessage.error('加载专项资金项目失败')}finally{loading.value=false}}
async function saveCurrent(){if(!form.fund_program_name.trim()||!form.fund_type)return ElMessage.warning('请填写专项资金项目名称和资金类型');saving.value=true;try{const saved=await saveSpecialFundContext(props.projectId,{...form,calculate_completeness:true});const index=contexts.value.findIndex(item=>item.id===saved.id);if(index>=0)contexts.value[index]=saved;else contexts.value.unshift(saved);selectContext(saved);emit('changed');ElMessage.success(contextReady(saved)?'专项资金背景已保存，可以用于深度分析':'专项资金背景已保存；资料仍不完整，系统会提示继续补充')}catch{ElMessage.error('保存专项资金项目失败')}finally{saving.value=false}}
async function removeCurrent(){if(!form.id)return;try{await ElMessageBox.confirm('删除后，新分析不再使用该专项资金项目背景。历史分析结果不会被删除。','删除专项资金项目',{type:'warning',confirmButtonText:'删除',cancelButtonText:'取消'});await deleteSpecialFundContext(props.projectId,form.id);contexts.value=contexts.value.filter(item=>item.id!==form.id);if(contexts.value.length)selectContext(contexts.value[0]);else newContext();emit('changed');ElMessage.success('专项资金项目已删除')}catch(error){if(error!=='cancel'&&error!=='close')ElMessage.error('删除专项资金项目失败')}}
</script>

<style scoped>
.context-intro{margin:-6px 0 14px;padding:10px 12px;border-left:3px solid light-dark(#4385c5, var(--app-link));background:light-dark(#f4f8fd, var(--app-surface));color:light-dark(#63758c, var(--app-muted));font-size:13px}.context-workspace{display:grid;grid-template-columns:330px minmax(0,1fr);min-height:610px;border:1px solid light-dark(#dce5ef, var(--app-border))}.context-workspace aside{padding:14px;border-right:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f8fafc, var(--app-surface))}.list-head,.form-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px}.list-head>div,.form-head>div{display:grid;gap:3px}.list-head span,.form-head span{color:light-dark(#7a8798, var(--app-muted));font-size:12px}.context-item{display:grid;width:100%;gap:5px;margin-bottom:8px;padding:11px 12px;text-align:left;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface));cursor:pointer}.context-item:hover,.context-item.active{border-color:light-dark(#4385c5, var(--app-link));background:light-dark(#f3f8fe, var(--app-surface))}.context-item strong{color:light-dark(#273f5d, var(--app-link))}.context-item span,.context-item small{color:light-dark(#708096, var(--app-muted))}.context-item .el-tag{justify-self:start}.context-workspace main{padding:16px 18px;overflow:auto}.context-form{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 14px}.context-form .el-form-item{margin-bottom:14px}.context-form .wide{grid-column:1/-1}.form-section{display:flex;align-items:baseline;gap:10px;margin:8px 0 14px;padding-bottom:8px;border-bottom:1px solid light-dark(#dce5ef, var(--app-border));color:light-dark(#284765, var(--app-link))}.form-section span{color:light-dark(#7a8798, var(--app-muted));font-size:12px}.context-form :deep(.el-select),.context-form :deep(.el-date-editor),.context-form :deep(.el-input-number){width:100%}.completeness{display:grid;grid-template-columns:220px minmax(0,1fr);align-items:start;gap:18px;width:100%}.check-list{display:flex;flex-wrap:wrap;gap:6px 12px}.check-list span{color:light-dark(#a06125, var(--app-warning));font-size:12px}.check-list span.done{color:light-dark(#26845a, var(--app-positive))}@media(max-width:960px){.context-workspace{grid-template-columns:1fr}.context-workspace aside{border-right:0;border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.context-form{grid-template-columns:1fr 1fr}.completeness{grid-template-columns:1fr}}
.candidate-list{display:grid;gap:7px;margin-top:18px;padding-top:14px;border-top:1px solid light-dark(#dce5ef, var(--app-border))}.candidate-head{display:grid;gap:3px;margin-bottom:2px}.candidate-head strong{color:light-dark(#654f25, var(--app-warning))}.candidate-head span{color:light-dark(#8b7959, var(--app-warning));font-size:12px}.candidate-item{display:grid;gap:4px;width:100%;padding:10px 11px;text-align:left;border:1px solid light-dark(#ead9b7, var(--app-border));background:light-dark(#fffaf0, var(--app-warning-soft));cursor:pointer}.candidate-item:hover{border-color:light-dark(#c9953d, var(--app-warning));background:light-dark(#fff6e3, var(--app-warning-soft))}.candidate-item strong{color:light-dark(#614b24, var(--app-warning))}.candidate-item span,.candidate-item small{color:light-dark(#8b7959, var(--app-warning));font-size:12px}
</style>

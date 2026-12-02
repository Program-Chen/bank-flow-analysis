<template>
  <el-dialog v-model="visible" title="确认主要对象的身份与职权" width="min(1180px, 96vw)" destroy-on-close @open="loadProfile">
    <el-alert type="info" :closable="false" show-icon title="这些信息只用于决定扫描范围和线索排序，不会直接形成违法违纪结论。" />
    <div class="profile-layout" v-loading="loading">
      <section>
        <h4>任职身份</h4>
        <el-form label-position="top" class="identity-form">
          <el-form-item label="主要对象"><el-input :model-value="person?.person_name || '-'" disabled /></el-form-item>
          <el-form-item label="身份类型"><el-select v-model="form.subject_type"><el-option v-for="item in subjectTypes" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
          <el-form-item label="任职单位"><el-select v-model="form.organization_id" filterable clearable placeholder="选择项目中已建档的单位" @change="syncOrganization"><el-option v-for="item in companies" :key="item.id" :label="`${item.company_name} · ${organizationTypeLabel(item.organization_type)}`" :value="item.id" /></el-select></el-form-item>
          <el-form-item label="单位所有制或性质"><el-select v-model="form.organization_ownership_type" clearable placeholder="按涉案期间实际情况选择"><el-option label="政府部门" value="government"/><el-option label="事业单位" value="public_institution"/><el-option label="国有企业" value="state_owned"/><el-option label="集体组织" value="collective"/><el-option label="非国有企业" value="non_state_owned"/><el-option label="其他或待核实" value="other"/></el-select></el-form-item>
          <el-form-item v-if="form.organization_id" label="单位对公账户" class="organization-account-hint"><el-alert :type="verifiedEmploymentAccounts.length ? 'success' : 'warning'" :closable="false" show-icon :title="verifiedEmploymentAccounts.length ? `已关联 ${employmentAccounts.length} 个单位账户，其中 ${verifiedEmploymentAccounts.length} 个已核实` : '该单位尚未关联已核实对公账户，只能使用其他已确认资金事实进行分析'" /></el-form-item>
          <el-form-item label="具体职务"><el-input v-model="form.position_name" placeholder="例如：分管工程项目副县长" /></el-form-item>
          <el-form-item label="职级"><el-input v-model="form.position_level" clearable /></el-form-item>
          <el-form-item label="任职依据"><el-input v-model="form.appointment_source" clearable placeholder="例如：任免文件、劳动合同或工商资料" /></el-form-item>
          <el-form-item label="任职开始"><el-date-picker v-model="form.role_start_date" type="date" value-format="YYYY-MM-DD" clearable /></el-form-item>
          <el-form-item label="任职结束"><el-date-picker v-model="form.role_end_date" type="date" value-format="YYYY-MM-DD" clearable /></el-form-item>
          <el-form-item label="履行公共职责"><el-select v-model="form.public_duty_status"><el-option label="已确认" value="confirmed" /><el-option label="待核实" value="pending" /><el-option label="不适用" value="not_applicable" /></el-select></el-form-item>
          <el-form-item v-if="isVillageSubject" label="本次事项属于"><el-select v-model="villageDutyTrack"><el-option label="协助政府管理补偿、补助等事项" value="ASSIST_GOV_ADMINISTRATION" /><el-option label="管理村集体资金、资产或工程" value="MANAGE_VILLAGE_COLLECTIVE_AFFAIRS" /><el-option label="两类事项都有或暂时无法区分" value="MIXED_OR_UNKNOWN" /></el-select></el-form-item>
          <el-form-item label="画像状态"><el-select v-model="form.verification_status"><el-option label="已核实" value="verified" /><el-option label="待核实" value="pending" /></el-select></el-form-item>
        </el-form>
      </section>

      <section class="authority-selector">
        <h4>实际职权</h4>
        <el-select v-model="authorityTags" multiple filterable collapse-tags collapse-tags-tooltip placeholder="选择与案件有关的实际职权" @change="syncAuthorityDetails">
          <el-option-group v-for="group in catalog.authority_groups" :key="group.label" :label="group.label">
            <el-option v-for="item in group.options" :key="item.value" :value="item.value" :label="item.label" />
          </el-option-group>
        </el-select>
        <h4>管理资源</h4>
        <el-select v-model="resourceTags" multiple filterable collapse-tags collapse-tags-tooltip clearable placeholder="选择能够管理或影响的资金、资产和资源" @change="syncResourceDetails">
          <el-option-group v-for="group in catalog.resource_groups" :key="group.label" :label="group.label">
            <el-option v-for="item in group.options" :key="item.value" :value="item.value" :label="item.label" />
          </el-option-group>
        </el-select>
      </section>

      <section class="wide-section">
        <div class="section-head"><div><h4>职权依据与有效时间</h4><p>每项职权分别记录生效时间和依据，避免把当前职务错误套用到过去流水。</p></div></div>
        <el-empty v-if="!authorityTags.length" description="尚未选择实际职权" :image-size="48" />
        <el-collapse v-else class="period-collapse">
          <el-collapse-item v-for="tag in authorityTags" :key="tag" :name="tag" :title="optionLabel(tag)">
            <PeriodEditor :record="authorityDetails[tag]" />
          </el-collapse-item>
        </el-collapse>
      </section>

      <section class="wide-section">
        <div class="section-head"><div><h4>管理资源依据与有效时间</h4><p>资源范围可以与职权时间不同，未确认的内容请保留“待核实”。</p></div></div>
        <el-empty v-if="!resourceTags.length" description="尚未选择管理资源" :image-size="48" />
        <el-collapse v-else class="period-collapse">
          <el-collapse-item v-for="tag in resourceTags" :key="tag" :name="tag" :title="optionLabel(tag)">
            <PeriodEditor :record="resourceDetails[tag]" />
          </el-collapse-item>
        </el-collapse>
      </section>

      <section class="wide-section">
        <h4>关系人和控制范围</h4>
        <div class="relation-form">
          <el-form-item label="重点关系人"><el-select v-model="form.related_person_ids" multiple filterable collapse-tags clearable><el-option v-for="item in relatedPeople" :key="item.person_id" :label="item.person_name" :value="item.person_id" /></el-select></el-form-item>
          <el-form-item label="明确控制或使用的账户"><el-select v-model="form.controlled_account_ids" multiple filterable collapse-tags clearable><el-option v-for="item in accounts" :key="item.account_id || item.account_number" :label="`${item.owner_name || item.account_name || '所有人待确认'} · ${item.account_number}`" :value="item.account_id" :disabled="!item.account_id" /></el-select></el-form-item>
          <el-form-item label="明确控制的单位"><el-select v-model="form.controlled_company_ids" multiple filterable collapse-tags clearable><el-option v-for="item in companies" :key="item.id" :label="item.company_name" :value="item.id" /></el-select></el-form-item>
        </div>
      </section>

      <section class="wide-section">
        <div class="section-head"><div><h4>履职事项</h4><p>记录审批、拨付、验收等关键时间，系统才会把资金往来放到正确时间背景中比较。</p></div><el-button @click="addDutyEvent">新增事项</el-button></div>
        <el-empty v-if="!dutyEvents.length" description="尚未登记履职事项" :image-size="56" />
        <article v-for="(item, index) in dutyEvents" :key="index" class="event-card">
          <div class="event-head"><strong>事项 {{ index + 1 }}</strong><el-tooltip content="删除该事项"><el-button :icon="Delete" circle plain type="danger" @click="dutyEvents.splice(index, 1)" /></el-tooltip></div>
          <div class="event-fields">
            <label><span>事项类型</span><el-select v-model="item.event_type" placeholder="选择事项类型" filterable><el-option v-for="option in eventTypes" :key="option.value" :label="option.label" :value="option.value" /></el-select></label>
            <label class="event-name"><span>事项名称</span><el-input v-model="item.event_name" placeholder="例如：测试工程第三批工程款审批" /></label>
            <label><span>开始日期</span><el-date-picker v-model="item.event_date" type="date" value-format="YYYY-MM-DD" clearable /></label>
            <label><span>结束日期</span><el-date-picker v-model="item.event_end_date" type="date" value-format="YYYY-MM-DD" clearable /></label>
            <label><span>项目名称</span><el-input v-model="item.project_name" clearable /></label>
            <label><span>合同编号</span><el-input v-model="item.contract_id" clearable /></label>
            <label class="event-wide"><span>涉及单位</span><el-select v-model="item.organization_id" filterable clearable placeholder="选择办理、付款或项目所属单位"><el-option v-for="company in companies" :key="company.id" :label="company.company_name" :value="company.id" /></el-select></label>
            <label class="event-wide"><span>涉及人员或单位</span><el-select v-model="item.counterparty_ids" multiple filterable collapse-tags collapse-tags-tooltip clearable placeholder="选择受益人、服务对象、供应商或其他相对方"><el-option-group label="人员"><el-option v-for="candidate in props.people" :key="`person-${candidate.person_id}`" :label="candidate.person_name" :value="candidate.person_id" /></el-option-group><el-option-group label="单位"><el-option v-for="company in companies" :key="`company-${company.id}`" :label="company.company_name" :value="company.id" /></el-option-group></el-select></label>
            <label><span>验收或拨付依据</span><el-input v-model="item.acceptance_reference" clearable /></label>
            <label><span>核实状态</span><el-select v-model="item.verification_status"><el-option label="已核实" value="verified"/><el-option label="待核实" value="pending"/><el-option label="已排除" value="excluded"/></el-select></label>
            <label><span>信息来源类型</span><el-select v-model="item.information_nature"><el-option label="客观材料" value="objective_record"/><el-option label="办案判断" value="case_assessment"/><el-option label="人员陈述" value="statement"/><el-option label="系统提示" value="system_inference"/></el-select></label>
            <label><span>可信度（0-1）</span><el-input-number v-model="item.confidence" :min="0" :max="1" :step="0.05" :precision="2" /></label>
            <label class="event-wide"><span>关联流水编号</span><el-input v-model="item.related_transaction_ids_text" placeholder="多个编号用逗号分隔" clearable /></label>
            <label class="event-wide"><span>来源材料编号</span><el-input v-model="item.source_document_ids_text" placeholder="多个编号用逗号分隔" clearable /></label>
            <label class="event-full"><span>事项依据说明</span><el-input v-model="item.source_text" type="textarea" :rows="2" placeholder="例如：2025年4月1日项目付款审批表载明由该人员审核" /></label>
            <label class="event-full"><span>可能的正常解释（仅作待核对）</span><el-input v-model="item.normal_explanations_text" type="textarea" :rows="2" placeholder="例如：当事人称款项对应真实借款，需核对借据和实际用途；这里填写不会自动降低线索顺序" /></label>
          </div>
        </article>
      </section>
    </div>
    <template #footer><el-button @click="visible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存并用于分析</el-button></template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, defineComponent, h, reactive, ref, resolveComponent } from 'vue'
import { Trash2 as Delete } from '@lucide/vue'
import { ElMessage } from 'element-plus'
import axios from 'axios'
import { fetchEntities, fetchSubjectEnhancedProfile, fetchSubjectProfileOptions, fetchTransactionAccounts, saveSubjectEnhancedProfile } from '../api/projects'
import type { SubjectEnhancedProfile, SubjectProfileOptionCatalog, TransactionAccount } from '../types/project'

const props = defineProps<{ modelValue: boolean; projectId: string; person: any; people: any[] }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [profile: SubjectEnhancedProfile] }>()
const visible = computed({ get: () => props.modelValue, set: (value) => emit('update:modelValue', value) })
const loading = ref(false), saving = ref(false)
const accounts = ref<TransactionAccount[]>([]), companies = ref<any[]>([])
const authorityTags = ref<string[]>([]), resourceTags = ref<string[]>([]), dutyEvents = ref<any[]>([])
const historicalEventTypes = ref<Array<{value:string;label:string}>>([])
const authorityDetails = reactive<Record<string, any>>({}), resourceDetails = reactive<Record<string, any>>({})
const catalog = reactive<SubjectProfileOptionCatalog>({ subject_types:[], authority_groups:[], resource_groups:[] })
const form = reactive<any>({ subject_type:'GOVERNMENT_LEADER', legal_status_tags:[], organization_id:'', organization_type:'', organization_ownership_type:'', position_name:'', position_level:'', appointment_source:'', role_start_date:'', role_end_date:'', public_duty_status:'confirmed', verification_status:'verified', related_person_ids:[], controlled_account_ids:[], controlled_company_ids:[] })
const relatedPeople = computed(() => props.people.filter(item => item.person_id !== props.person?.person_id))
const villageSubjectTypes = new Set(['VILLAGE_SECRETARY','VILLAGE_DIRECTOR','GRASSROOTS_ORGANIZATION_MANAGER'])
const isVillageSubject = computed(() => villageSubjectTypes.has(form.subject_type))
const villageDutyTrack = computed({
  get:()=>form.legal_status_tags?.find((item:string)=>['ASSIST_GOV_ADMINISTRATION','MANAGE_VILLAGE_COLLECTIVE_AFFAIRS','MIXED_OR_UNKNOWN'].includes(item))||'MIXED_OR_UNKNOWN',
  set:(value:string)=>{form.legal_status_tags=[value]},
})
const subjectTypes = computed(()=>catalog.subject_types)
const authorityOptions = computed(()=>catalog.authority_groups.flatMap(group=>group.options))
const resourceOptions = computed(()=>catalog.resource_groups.flatMap(group=>group.options))
const eventTypes = computed(()=>[...authorityOptions.value,...historicalEventTypes.value])
const employmentAccounts = computed(()=>accounts.value.filter(item=>item.owner_entity_type==='company'&&item.owner_entity_id===form.organization_id))
const verifiedEmploymentAccounts = computed(()=>employmentAccounts.value.filter(item=>item.ownership_status==='verified'||(item as any).verification_status==='verified'))
const optionLabel=(value:string)=>[...authorityOptions.value,...resourceOptions.value].find(item=>item.value===value)?.label||value
const organizationTypeLabel=(value:string)=>({government:'政府部门',collective:'集体组织',institution:'事业单位',company:'企业'} as Record<string,string>)[value]||'单位性质待核实'

const PeriodEditor = defineComponent({
  props:{record:{type:Object,required:true}},
  setup(props){return()=>h('div',{class:'period-editor'},[
    h('label',{},['开始日期',h(resolveComponent('el-date-picker') as any,{modelValue:props.record.valid_from,'onUpdate:modelValue':(v:string)=>props.record.valid_from=v,type:'date','value-format':'YYYY-MM-DD',clearable:true})]),
    h('label',{},['结束日期',h(resolveComponent('el-date-picker') as any,{modelValue:props.record.valid_to,'onUpdate:modelValue':(v:string)=>props.record.valid_to=v,type:'date','value-format':'YYYY-MM-DD',clearable:true})]),
    h('label',{},['核实状态',h(resolveComponent('el-select') as any,{modelValue:props.record.verification_status,'onUpdate:modelValue':(v:string)=>props.record.verification_status=v},()=>[h(resolveComponent('el-option') as any,{label:'已核实',value:'verified'}),h(resolveComponent('el-option') as any,{label:'待核实',value:'pending'})])]),
    h('label',{},['信息属性',h(resolveComponent('el-select') as any,{modelValue:props.record.information_nature,'onUpdate:modelValue':(v:string)=>props.record.information_nature=v},()=>[h(resolveComponent('el-option') as any,{label:'客观材料',value:'objective_record'}),h(resolveComponent('el-option') as any,{label:'办案判断',value:'case_assessment'}),h(resolveComponent('el-option') as any,{label:'人员陈述',value:'statement'}),h(resolveComponent('el-option') as any,{label:'系统提示',value:'system_inference'})])]),
    h('label',{},['可信度（0-1）',h(resolveComponent('el-input-number') as any,{modelValue:props.record.confidence,'onUpdate:modelValue':(v:number)=>props.record.confidence=v,min:0,max:1,step:.05,precision:2})]),
    h('label',{},['来源材料编号',h(resolveComponent('el-input') as any,{modelValue:props.record.source_id,'onUpdate:modelValue':(v:string)=>props.record.source_id=v,clearable:true,placeholder:'可不填'})]),
    h('label',{class:'source-text'},['依据说明',h(resolveComponent('el-input') as any,{modelValue:props.record.source_text,'onUpdate:modelValue':(v:string)=>props.record.source_text=v,clearable:true,placeholder:'例如：分工文件载明负责工程款审核'})]),
  ])}
})

function reset(profile: SubjectEnhancedProfile | null) {
  Object.assign(form, { subject_type:profile?.subject_type||'GOVERNMENT_LEADER', legal_status_tags:[...(profile?.legal_status_tags||[])], organization_id:profile?.organization_id||'', organization_type:profile?.organization_type||'', organization_ownership_type:profile?.organization_ownership_type||'', position_name:profile?.position_name||'', position_level:profile?.position_level||'', appointment_source:profile?.appointment_source||'', role_start_date:profile?.role_start_date||'', role_end_date:profile?.role_end_date||'', public_duty_status:profile?.public_duty_status||'confirmed', verification_status:profile?.verification_status||'verified', related_person_ids:[...(profile?.related_person_ids||[])], controlled_account_ids:[...(profile?.controlled_account_ids||[])], controlled_company_ids:[...(profile?.controlled_company_ids||[])] })
  authorityTags.value = (profile?.authorities||[]).map((item:any)=>String(item.authority_tag||'')).filter(Boolean)
  resourceTags.value = (profile?.resources||[]).map((item:any)=>String(item.resource_tag||'')).filter(Boolean)
  replacePeriodDetails(authorityDetails, profile?.authorities||[], 'authority_tag')
  replacePeriodDetails(resourceDetails, profile?.resources||[], 'resource_tag')
  const knownEventTypes=new Set(authorityOptions.value.map(item=>item.value))
  historicalEventTypes.value=Array.from(new Set((profile?.duty_events||[]).map((item:any)=>String(item.event_type||'')).filter(value=>value&&!knownEventTypes.has(value)))).map(value=>({value,label:`历史事项类型：${value}`}))
  dutyEvents.value = (profile?.duty_events||[]).map((item:any)=>({ event_type:item.event_type||'', event_name:item.event_name||'', event_date:item.event_date||'', event_end_date:item.event_end_date||'', organization_id:item.organization_id||'', counterparty_ids:[...(item.counterparty_ids||[])], project_name:item.project_name||'', contract_id:item.contract_id||'', acceptance_reference:item.acceptance_reference||'', related_transaction_ids_text:(item.related_transaction_ids||[]).join('，'), source_document_ids_text:(item.source_document_ids||[]).join('，'), normal_explanations_text:(item.normal_explanations||[]).join('\n'), verification_status:item.verification_status||'verified', information_nature:item.information_nature||'case_assessment', source_text:item.source_text||'', confidence:Number(item.confidence??.9) }))
}
function syncOrganization(value:string){
  const selected=companies.value.find(item=>item.id===value)
  form.organization_type=selected?.organization_type||''
  if(!value){form.organization_ownership_type='';return}
  const suggested=({government:'government',collective:'collective',institution:'public_institution'} as Record<string,string>)[selected?.organization_type]
  if(suggested)form.organization_ownership_type=suggested
}
function defaultPeriod(){return{valid_from:form.role_start_date||'',valid_to:form.role_end_date||'',confidence:.9,verification_status:form.verification_status||'pending',information_nature:'case_assessment',source_id:'',source_text:''}}
function replacePeriodDetails(target:Record<string,any>, rows:Array<Record<string,unknown>>, key:string){
  Object.keys(target).forEach(item=>delete target[item])
  rows.forEach(row=>{const tag=String(row[key]||'');if(tag)target[tag]={...defaultPeriod(),...row}})
}
function syncPeriodDetails(tags:string[], target:Record<string,any>){tags.forEach(tag=>{if(!target[tag])target[tag]=defaultPeriod()})}
function syncAuthorityDetails(){syncPeriodDetails(authorityTags.value,authorityDetails)}
function syncResourceDetails(){syncPeriodDetails(resourceTags.value,resourceDetails)}
function preserveHistoricalOptions(profile:SubjectEnhancedProfile|null){
  const append=(rows:Array<Record<string,unknown>>,key:string,groups:any[],label:string)=>{
    const known=new Set(groups.flatMap(group=>group.options).map((item:any)=>item.value))
    const legacy=rows.map(row=>String(row[key]||'')).filter(value=>value&&!known.has(value))
    if(legacy.length)groups.push({label,options:legacy.map(value=>({value,label:`历史标签：${value}`}))})
  }
  append(profile?.authorities||[],'authority_tag',catalog.authority_groups,'历史职权标签')
  append(profile?.resources||[],'resource_tag',catalog.resource_groups,'历史资源标签')
}
async function loadProfile() {
  if (!props.projectId || !props.person?.person_id) return
  loading.value=true
  try { const [profile, accountRows, companyRows, options] = await Promise.all([fetchSubjectEnhancedProfile(props.projectId, props.person.person_id), fetchTransactionAccounts(props.projectId), fetchEntities(props.projectId,'company'),fetchSubjectProfileOptions(props.projectId)]);accounts.value=accountRows;companies.value=companyRows;Object.assign(catalog,options);preserveHistoricalOptions(profile);reset(profile) }
  catch(error){ElMessage.error(axios.isAxiosError(error)?error.response?.data?.detail||'加载主体画像失败':'加载主体画像失败')}
  finally{loading.value=false}
}
function addDutyEvent(){dutyEvents.value.push({event_type:'PROJECT_PAYMENT_APPROVAL',event_name:'',event_date:'',event_end_date:'',organization_id:'',counterparty_ids:[],project_name:'',contract_id:'',acceptance_reference:'',related_transaction_ids_text:'',source_document_ids_text:'',normal_explanations_text:'',verification_status:'pending',information_nature:'case_assessment',source_text:'',confidence:.8})}
function splitValues(value:unknown){return String(value||'').split(/[，,;；\n]/).map(item=>item.trim()).filter((item,index,all)=>item&&all.indexOf(item)===index)}
async function save(){
  if(!form.position_name.trim())return ElMessage.warning('请填写主要对象在涉案期间的具体职务')
  if(!form.role_start_date&&!form.role_end_date)return ElMessage.warning('请至少填写任职开始或结束时间')
  if(form.role_start_date&&form.role_end_date&&form.role_start_date>form.role_end_date)return ElMessage.warning('任职开始日期不能晚于结束日期')
  if(!authorityTags.value.length)return ElMessage.warning('请至少确认一项与案件有关的实际职权')
  const periodRows=[...authorityTags.value.map(tag=>authorityDetails[tag]),...resourceTags.value.map(tag=>resourceDetails[tag])]
  if(periodRows.some(item=>!item.valid_from&&!item.valid_to))return ElMessage.warning('每项职权和管理资源至少需要填写一个生效日期')
  if(periodRows.some(item=>item.valid_from&&item.valid_to&&item.valid_from>item.valid_to))return ElMessage.warning('职权或管理资源的开始日期不能晚于结束日期')
  const invalidEvent=dutyEvents.value.find(item=>!item.event_type||!String(item.event_name||'').trim())
  if(invalidEvent)return ElMessage.warning('每项履职事项都需要填写事项类型和名称')
  if(dutyEvents.value.some(item=>item.event_date&&item.event_end_date&&item.event_date>item.event_end_date))return ElMessage.warning('履职事项的开始日期不能晚于结束日期')
  if(dutyEvents.value.some(item=>!item.event_date&&!item.event_end_date&&!String(item.project_name||'').trim()&&!String(item.contract_id||'').trim()&&!splitValues(item.related_transaction_ids_text).length))return ElMessage.warning('每项履职事项至少需要日期、项目、合同或关联流水中的一项依据')
  saving.value=true
  try{
    const normalizedEvents=dutyEvents.value.map(item=>({...item,event_name:String(item.event_name).trim(),related_transaction_ids:splitValues(item.related_transaction_ids_text),source_document_ids:splitValues(item.source_document_ids_text),normal_explanations:splitValues(item.normal_explanations_text),related_transaction_ids_text:undefined,source_document_ids_text:undefined,normal_explanations_text:undefined}))
    const payload:SubjectEnhancedProfile={...form,public_duty_confidence:.9,legal_status_verification:form.verification_status,authorities:authorityTags.value.map(authority_tag=>({authority_tag,...authorityDetails[authority_tag]})),resources:resourceTags.value.map(resource_tag=>({resource_tag,...resourceDetails[resource_tag]})),duty_events:normalizedEvents}
    const saved=await saveSubjectEnhancedProfile(props.projectId,props.person.person_id,payload);emit('saved',saved);visible.value=false;ElMessage.success('主体身份与职权信息已保存')
  }catch(error){ElMessage.error(axios.isAxiosError(error)?error.response?.data?.detail||'保存主体画像失败':'保存主体画像失败')}
  finally{saving.value=false}
}
</script>

<style scoped>
.profile-layout{display:grid;grid-template-columns:1fr 1fr;gap:18px 24px;margin-top:16px}.profile-layout section{min-width:0}.profile-layout h4{margin:0 0 12px;color:light-dark(#233f60, var(--app-link))}.identity-form{display:grid;grid-template-columns:1fr 1fr;gap:0 12px}.identity-form :deep(.el-select),.identity-form :deep(.el-date-editor),.authority-selector :deep(.el-select){width:100%}.identity-form :deep(.organization-account-hint){grid-column:1/-1}.identity-form :deep(.organization-account-hint .el-alert){padding:8px 10px}.authority-selector h4:not(:first-child){margin-top:24px}.wide-section{grid-column:1/-1;border-top:1px solid light-dark(#dce5ef, var(--app-border));padding-top:16px}.relation-form{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.relation-form :deep(.el-select){width:100%}.section-head{display:flex;justify-content:space-between;align-items:flex-start}.section-head h4{margin-bottom:4px}.section-head p{margin:0;color:light-dark(#758398, var(--app-muted));font-size:12px}.period-collapse{margin-top:10px}.period-collapse :deep(.el-collapse-item__header){font-weight:600;color:light-dark(#284765, var(--app-link))}.period-collapse :deep(.period-editor){display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:12px;padding:4px 2px 14px}.period-collapse :deep(.period-editor label){display:flex;flex-direction:column;gap:6px;color:light-dark(#5c6c7d, var(--app-muted));font-size:12px}.period-collapse :deep(.period-editor .el-date-editor),.period-collapse :deep(.period-editor .el-select),.period-collapse :deep(.period-editor .el-input-number){width:100%}.period-collapse :deep(.period-editor .source-text){grid-column:span 2}.event-card{margin-top:10px;padding:12px 14px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f9fbfd, var(--app-surface))}.event-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}.event-head strong{color:light-dark(#31516f, var(--app-link))}.event-fields{display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:11px 12px}.event-fields label{display:flex;flex-direction:column;gap:6px;color:light-dark(#5c6c7d, var(--app-muted));font-size:12px}.event-fields :deep(.el-date-editor),.event-fields :deep(.el-select),.event-fields :deep(.el-input-number){width:100%}.event-name,.event-wide{grid-column:span 2}.event-full{grid-column:1/-1}@media(max-width:900px){.profile-layout{grid-template-columns:1fr}.wide-section{grid-column:auto}.relation-form{grid-template-columns:1fr}.event-fields{grid-template-columns:1fr 1fr}.event-name,.event-wide,.event-full{grid-column:1/-1}.period-collapse :deep(.period-editor){grid-template-columns:1fr 1fr}.period-collapse :deep(.period-editor .source-text){grid-column:1/-1}}
</style>

<template>
  <div class="section person-page">
    <div class="page-head">
      <div><h2>{{ pageTitle('/people') }}</h2></div>
      <el-button v-if="workspaceTab==='intake'" type="primary" :loading="parsing" :disabled="!projectId||!text.trim()" @click="parse">解析人员信息</el-button>
    </div>
    <div class="scope-bar"><span>当前项目</span><el-select v-model="projectId" filterable><el-option v-for="item in projects" :key="item.id" :label="`${item.project_name}（${item.project_code}）`" :value="item.id"/></el-select></div>

    <el-tabs v-model="workspaceTab" class="section-tabs">
      <el-tab-pane label="人员档案" name="people">
        <div class="summary-strip">
          <div><span>已建档人员</span><strong>{{ people.length }}</strong></div>
          <div><span>身份待核实</span><strong class="warning">{{ pendingPeople }}</strong></div>
          <div><span>已关联账户</span><strong>{{ linkedAccountCount }}</strong></div>
          <div><span>关系记录</span><strong>{{ relationCount }}</strong></div>
        </div>
        <div class="list-tools">
          <el-input v-model="personKeyword" clearable placeholder="搜索姓名、别名、身份证号、单位或角色"/>
          <el-select v-model="personStatus"><el-option label="全部状态" value=""/><el-option label="已核实" value="verified"/><el-option label="待核实" value="pending"/></el-select>
          <el-button @click="loadPeople">刷新</el-button>
        </div>
        <el-table :data="filteredPeople" stripe height="calc(100vh - 320px)" empty-text="当前项目暂无人员信息" @row-click="openPerson">
          <el-table-column prop="person_name" label="人员" min-width="150" sortable><template #default="{row}"><div class="person-name"><strong>{{ row.person_name }}</strong><small>{{ aliasesText(row.aliases) }}</small></div></template></el-table-column>
          <el-table-column prop="case_role" label="案件角色" min-width="150" sortable><template #default="{row}">{{ row.case_role||row.role_tag||'待补充' }}</template></el-table-column>
          <el-table-column prop="work_unit" label="工作单位及职务" min-width="230"><template #default="{row}">{{ [row.work_unit,row.job_title].filter(Boolean).join(' · ')||'待补充' }}</template></el-table-column>
          <el-table-column prop="fund_role" label="资金角色" min-width="150"><template #default="{row}">{{ row.fund_role||'待研判' }}</template></el-table-column>
          <el-table-column prop="account_count" label="关联账户" width="110" sortable><template #default="{row}">{{ row.account_count||0 }} 个</template></el-table-column>
          <el-table-column prop="relation_count" label="关系" width="90" sortable><template #default="{row}">{{ row.relation_count||0 }} 条</template></el-table-column>
          <el-table-column prop="verification_status" label="核实状态" width="120" sortable><template #default="{row}"><el-tag :type="row.verification_status==='verified'?'success':'warning'">{{ row.verification_status==='verified'?'已核实':'待核实' }}</el-tag></template></el-table-column>
          <el-table-column label="操作" width="100"><template #default="{row}"><el-button link type="primary" @click.stop="openPerson(row)">查看档案</el-button></template></el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="文字建档" name="intake">
        <div class="workspace">
          <section class="source-pane"><h3>人员情况描述</h3><el-input v-model="text" type="textarea" :rows="18" maxlength="20000" show-word-limit placeholder="输入人员身份、任职经历、关联公司、使用账户、人员关系及案件角色……"/><div class="notice">原文作为信息依据保留；系统推测不会直接标记为已核实事实。</div></section>
          <section class="result-pane"><div class="result-head"><div><h3>结构化提取结果</h3><p class="muted">逐项修改并确认后写入人员档案</p></div><el-button type="success" :disabled="!batchId" @click="confirm">确认入库</el-button></div>
            <el-alert v-if="result?.engine" :title="result.engine==='ollama+rules'?'本地模型与规则联合提取':'当前使用离线规则提取'" type="info" :closable="false" class="engine-alert"/>
            <div v-if="result?.candidates?.length" class="candidate-box"><strong>发现 {{ result.candidates.length }} 个可能重复主体</strong><div v-for="(item,index) in result.candidates" :key="index">{{ item.source_name }}：{{ item.reason }}（{{ Math.round(item.score*100) }}%）</div></div>
            <el-tabs v-if="result" v-model="activeTab">
              <el-tab-pane label="人员" name="people"><EntityTable :items="result.people" :columns="personExtractColumns"/></el-tab-pane>
              <el-tab-pane label="公司" name="companies"><EntityTable :items="result.companies" :columns="companyExtractColumns"/></el-tab-pane>
              <el-tab-pane label="账户" name="accounts"><EntityTable :items="result.accounts" :columns="accountExtractColumns"/></el-tab-pane>
              <el-tab-pane label="关系与线索" name="relations"><EntityTable :items="[...result.relations,...result.clues]" :columns="relationExtractColumns"/></el-tab-pane>
            </el-tabs><el-empty v-else description="输入人员情况后开始解析"/>
          </section>
        </div>
      </el-tab-pane>

      <el-tab-pane label="关联资料核实" name="support">
        <div class="support-head"><el-segmented v-model="objectType" :options="supportOptions" @change="loadSupportList"/><span class="muted">人员之外的关联资料，用于完善人员资金网络</span></div>
        <el-table :data="objectList" stripe height="calc(100vh - 280px)" @row-click="openSupport">
          <el-table-column prop="display_name" label="名称" min-width="220" sortable/>
          <el-table-column v-if="objectType==='company'" prop="credit_code" label="统一社会信用代码" min-width="210"/>
          <el-table-column v-if="objectType==='account'" prop="bank_name" label="银行" min-width="170"/>
          <el-table-column v-if="objectType==='account'" prop="account_name" label="开户名称" min-width="150"/>
          <el-table-column prop="verification_status" label="核实状态" width="140"><template #default="{row}"><el-button v-if="objectType==='account'" link :type="row.verification_status==='verified'?'success':'warning'" @click.stop="openOwnership(row)">{{ ownershipLabel(row.verification_status) }}</el-button><el-tag v-else :type="row.verification_status==='verified'?'success':'warning'">{{ row.verification_status==='verified'?'已核实':'待核实' }}</el-tag></template></el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="重复人员合并" name="merge">
        <div class="merge-panel"><div class="result-head"><div><h3>重复人员合并</h3><p class="muted">先预览账户、关系和标签迁移范围；合并操作保留历史并支持撤销。</p></div><el-button :disabled="!mergeSourceId||!mergeTargetId||mergeSourceId===mergeTargetId" @click="previewMerge">预览合并</el-button></div>
          <div class="merge-controls"><el-select v-model="mergeSourceId" filterable placeholder="选择待合并人员"><el-option v-for="item in people" :key="item.id" :label="item.person_name" :value="item.id"/></el-select><el-select v-model="mergeTargetId" filterable placeholder="选择保留人员"><el-option v-for="item in people" :key="item.id" :label="item.person_name" :value="item.id"/></el-select></div>
          <el-table :data="mergeHistory.filter(item=>item.entity_type==='person')" size="small"><el-table-column prop="created_at" label="合并时间" min-width="180"><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column><el-table-column prop="status" label="状态" width="120"/><el-table-column label="操作" width="100"><template #default="{row}"><el-button v-if="row.status==='merged'" link type="primary" @click="undoMerge(row.id)">撤销</el-button></template></el-table-column></el-table>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-drawer v-model="personVisible" size="min(920px, 92vw)" :with-header="false" class="person-drawer">
      <div v-if="profile" class="profile-sheet">
        <div class="drawer-head"><div><span class="eyebrow">人员档案</span><h2>{{ profile.person.person_name }}</h2><p>{{ profile.person.case_role||profile.person.role_tag||'案件角色待补充' }} · {{ profile.person.verification_status==='verified'?'已核实':'待核实' }}</p></div><div><el-button @click="personVisible=false">关闭</el-button><el-button type="primary" :loading="savingProfile" @click="saveProfile">保存档案</el-button></div></div>
        <div class="profile-metrics"><div><span>关联账户</span><strong>{{ profile.summary.account_count }}</strong></div><div><span>已核实账户</span><strong>{{ profile.summary.verified_account_count }}</strong></div><div><span>人员/公司关系</span><strong>{{ profile.summary.relation_count }}</strong></div><div><span>待核实事项</span><strong class="warning">{{ profile.summary.pending_count }}</strong></div></div>
        <el-tabs v-model="profileTab">
          <el-tab-pane label="身份与角色" name="identity"><el-form :model="profileForm" label-position="top" class="profile-form">
            <el-form-item label="姓名"><el-input v-model="profileForm.person_name"/></el-form-item><el-form-item label="别名、曾用名"><el-input v-model="profileForm.aliasesText" placeholder="使用逗号分隔"/></el-form-item>
            <el-form-item label="性别"><el-select v-model="profileForm.gender" clearable><el-option label="男" value="男"/><el-option label="女" value="女"/><el-option label="未知" value="未知"/></el-select></el-form-item><el-form-item label="出生日期"><el-date-picker v-model="profileForm.birth_date" type="date" value-format="YYYY-MM-DD" clearable/></el-form-item>
            <el-form-item label="身份证号"><el-input v-model="profileForm.id_card_no"/></el-form-item><el-form-item label="联系电话"><el-input v-model="profileForm.phone"/></el-form-item>
            <el-form-item label="案件角色"><el-input v-model="profileForm.case_role" placeholder="如：被调查人、关联人员、财务人员"/></el-form-item><el-form-item label="资金角色"><el-input v-model="profileForm.fund_role" placeholder="如：资金接收人、代收人、中转人"/></el-form-item>
            <el-form-item label="核实状态"><el-select v-model="profileForm.verification_status"><el-option label="待核实" value="pending"/><el-option label="已核实" value="verified"/><el-option label="存在冲突" value="conflict"/></el-select></el-form-item><el-form-item label="信息属性"><el-select v-model="profileForm.information_attribute"><el-option label="客观资料" value="fact"/><el-option label="办案判断" value="judgment"/><el-option label="系统推断" value="inference"/></el-select></el-form-item>
            <el-form-item label="户籍地址" class="span-2"><el-input v-model="profileForm.household_address"/></el-form-item><el-form-item label="现居住地址" class="span-2"><el-input v-model="profileForm.current_address"/></el-form-item>
          </el-form></el-tab-pane>
          <el-tab-pane label="职业与经济能力" name="career"><el-form :model="profileForm" label-position="top" class="profile-form">
            <el-form-item label="工作单位"><el-input v-model="profileForm.work_unit"/></el-form-item><el-form-item label="部门"><el-input v-model="profileForm.department"/></el-form-item><el-form-item label="职务"><el-input v-model="profileForm.job_title"/></el-form-item><el-form-item label="职业"><el-input v-model="profileForm.occupation"/></el-form-item>
            <el-form-item label="是否公职人员"><el-switch v-model="profileForm.is_public_official"/></el-form-item><el-form-item label="年收入估算（元）"><el-input-number v-model="profileForm.annual_income" :min="0" :controls="false"/></el-form-item>
            <el-form-item label="经济能力说明" class="span-2"><el-input v-model="profileForm.economic_profile" type="textarea" :rows="5" placeholder="记录工资、经营、投资、资产和负债等已知情况及时间范围"/></el-form-item>
          </el-form></el-tab-pane>
          <el-tab-pane label="账户" name="accounts"><el-alert title="开户人、实际使用人和实际控制人可能不同。点击账户可继续核对归属。" type="info" :closable="false"/><el-table :data="profile.accounts" stripe class="profile-table" @row-click="openOwnership"><el-table-column prop="bank_name" label="银行" min-width="150"/><el-table-column prop="account_number" label="账号" min-width="210"/><el-table-column prop="account_type" label="账户类型" min-width="150"/><el-table-column prop="verification_status" label="归属状态" width="120"><template #default="{row}"><el-tag :type="row.verification_status==='verified'?'success':'warning'">{{ ownershipLabel(row.verification_status) }}</el-tag></template></el-table-column></el-table></el-tab-pane>
          <el-tab-pane label="关系" name="relations"><el-alert title="关系会随时间变化。未填写有效期的历史关系仍会参与分析，但系统会降低其证据权重。" type="info" :closable="false"/><el-table :data="profile.relations" stripe class="profile-table" empty-text="暂无人员或公司关系" @row-click="openRelation"><el-table-column prop="subject_text" label="主体" min-width="140"/><el-table-column prop="relation_type" label="关系" min-width="130"/><el-table-column prop="target_text" label="对象" min-width="170"/><el-table-column label="有效期" min-width="210"><template #default="{row}">{{ relationPeriod(row) }}</template></el-table-column><el-table-column prop="verification_status" label="核实状态" width="110"><template #default="{row}"><el-tag :type="row.verification_status==='verified'?'success':row.verification_status==='excluded'?'info':row.verification_status==='conflict'?'danger':'warning'">{{ relationStatusLabel(row.verification_status) }}</el-tag></template></el-table-column><el-table-column label="操作" width="90"><template #default="{row}"><el-button link type="primary" @click.stop="openRelation(row)">核对</el-button></template></el-table-column></el-table></el-tab-pane>
          <el-tab-pane label="信息依据" name="sources"><el-form :model="profileForm" label-position="top"><el-form-item label="主要信息来源"><el-select v-model="profileForm.source_type" clearable><el-option v-for="item in sourceTypes" :key="item" :label="item" :value="item"/></el-select></el-form-item><el-form-item label="原文或依据说明"><el-input v-model="profileForm.source_text" type="textarea" :rows="5"/></el-form-item></el-form><el-table :data="profile.information_sources" stripe><el-table-column prop="source_type" label="来源类型" width="140"/><el-table-column prop="source_text" label="原文或依据" min-width="320"/><el-table-column prop="status" label="核实状态" width="120"/></el-table></el-tab-pane>
        </el-tabs>
      </div><div v-else class="drawer-loading"><el-skeleton :rows="8" animated/></div>
    </el-drawer>

    <el-dialog v-model="mergePreviewVisible" title="确认人员合并" width="520px"><el-alert v-if="mergePreview" :title="mergePreview.warning" type="warning" :closable="false"/><div v-if="mergePreview" class="preview-lines"><div>待合并：{{ mergePreview.source.person_name }}</div><div>保留为：{{ mergePreview.target.person_name }}</div><div>受影响关系：{{ mergePreview.affected.relations }} 条</div><div>受影响人工标签：{{ mergePreview.affected.manual_tags }} 条</div></div><template #footer><el-button @click="mergePreviewVisible=false">取消</el-button><el-button type="danger" @click="confirmMerge">确认合并</el-button></template></el-dialog>
    <el-dialog v-model="relationVisible" title="核对主体关系" width="620px">
      <el-alert title="只填写能够确认的时间边界。无法确定日期时可留空，系统会标记为时间待核对。" type="info" :closable="false"/>
      <el-form :model="relationForm" label-position="top" class="relation-form">
        <el-form-item label="关系"><el-input v-model="relationForm.relation_type"/></el-form-item>
        <el-form-item label="核实状态"><el-select v-model="relationForm.verification_status"><el-option label="待核实" value="pending"/><el-option label="已核实" value="verified"/><el-option label="已排除" value="excluded"/><el-option label="存在冲突" value="conflict"/></el-select></el-form-item>
        <el-form-item label="开始日期"><el-date-picker v-model="relationForm.valid_from" type="date" value-format="YYYY-MM-DD" clearable/></el-form-item>
        <el-form-item label="结束日期"><el-date-picker v-model="relationForm.valid_to" type="date" value-format="YYYY-MM-DD" clearable/></el-form-item>
        <el-form-item label="可信度"><el-input-number v-model="relationForm.confidence" :min="0" :max="1" :step="0.05" :precision="2"/></el-form-item>
        <el-form-item label="信息属性"><el-select v-model="relationForm.information_attribute" clearable><el-option label="客观资料" value="fact"/><el-option label="办案判断" value="judgment"/><el-option label="系统推断" value="inference"/></el-select></el-form-item>
        <el-form-item label="依据说明" class="span-2"><el-input v-model="relationForm.source_text" type="textarea" :rows="4"/></el-form-item>
      </el-form>
      <template #footer><el-button @click="relationVisible=false">取消</el-button><el-button type="primary" :loading="relationSaving" @click="saveRelation">保存核对结果</el-button></template>
    </el-dialog>
    <AccountOwnershipDialog v-model="ownershipVisible" :project-id="projectId" :account="ownershipTarget" @updated="ownershipUpdated"/>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, defineComponent, h, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import axios from 'axios'
import { confirmEntities, fetchEntities, fetchMergeHistory, fetchMergePreview, fetchPersonInformationProfile, fetchProjects, mergeEntities, parseEntityText, undoEntityMerge, updateEntityRelation, updatePersonProfile } from '../../api/projects'
import { formatLocalDateTime } from '../../utils/datetime'
import type { Project } from '../../types/project'
import AccountOwnershipDialog from '../../components/AccountOwnershipDialog.vue'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'

const EntityTable=defineComponent({props:{items:{type:Array,default:()=>[]},columns:{type:Array,default:()=>[]}},setup(props){return()=>h('div',{class:'entity-list'},(props.items as any[]).map((item,index)=>h('div',{class:'entity-row',key:index},(props.columns as any[]).map(column=>h('div',{class:'entity-cell'},[h('span',{class:'cell-label'},column.label),h('el-input',{size:'small',modelValue:item[column.key]??'','onUpdate:modelValue':(value:string)=>{item[column.key]=value}})])))))}})
const projects=ref<Project[]>([]),projectId=ref(''),workspaceTab=ref('people'),people=ref<any[]>([]),objectList=ref<any[]>([]),objectType=ref('company')
const personKeyword=ref(''),personStatus=ref(''),personVisible=ref(false),profile=ref<any>(null),profileTab=ref('identity'),savingProfile=ref(false)
const text=ref(''),parsing=ref(false),batchId=ref(''),result=ref<any>(null),activeTab=ref('people'),route=useRoute()
const mergeSourceId=ref(''),mergeTargetId=ref(''),mergeHistory=ref<any[]>([]),mergePreview=ref<any>(null),mergePreviewVisible=ref(false)
const ownershipVisible=ref(false),ownershipTarget=ref<any>(null)
const relationVisible=ref(false),relationTarget=ref<any>(null),relationSaving=ref(false),relationForm=reactive<any>({})
const supportOptions=[{label:'公司资料',value:'company'},{label:'账户资料',value:'account'}]
const sourceTypes=['人工录入','询问笔录','讯问笔录','银行查询材料','工商登记资料','户籍资料','合同或账簿','系统算法推断']
const personExtractColumns=[{key:'name',label:'姓名'},{key:'role_tag',label:'身份标签'},{key:'case_role',label:'案件角色'},{key:'work_unit',label:'工作单位'},{key:'attribute',label:'信息属性'},{key:'confidence',label:'识别把握'}]
const companyExtractColumns=[{key:'name',label:'公司名称'},{key:'short_name',label:'简称'},{key:'attribute',label:'信息属性'},{key:'confidence',label:'识别把握'}]
const accountExtractColumns=[{key:'account_number',label:'账号'},{key:'account_tail',label:'尾号'},{key:'bank_name',label:'银行'},{key:'confidence',label:'识别把握'}]
const relationExtractColumns=[{key:'subject',label:'主体'},{key:'relation_type',label:'关系'},{key:'target',label:'对象'},{key:'valid_from',label:'开始日期'},{key:'valid_to',label:'结束日期'},{key:'description',label:'线索描述'},{key:'confidence',label:'识别把握'}]
const profileForm=reactive<any>({})
const filteredPeople=computed(()=>people.value.filter(row=>(!personStatus.value||row.verification_status===personStatus.value)&&(!personKeyword.value||[row.person_name,row.aliases,row.id_card_no,row.work_unit,row.case_role,row.role_tag,row.fund_role].some(v=>String(v||'').toLowerCase().includes(personKeyword.value.toLowerCase())))))
const pendingPeople=computed(()=>people.value.filter(row=>row.verification_status!=='verified').length)
const linkedAccountCount=computed(()=>people.value.reduce((sum,row)=>sum+Number(row.account_count||0),0))
const relationCount=computed(()=>people.value.reduce((sum,row)=>sum+Number(row.relation_count||0),0))
function aliasesText(value:any){try{const items=Array.isArray(value)?value:JSON.parse(value||'[]');return items.length?`别名：${items.join('、')}`:'无别名'}catch{return value?`别名：${value}`:'无别名'}}
async function loadPeople(){people.value=projectId.value?await fetchEntities(projectId.value,'person'):[]}
async function loadSupportList(){objectList.value=projectId.value?await fetchEntities(projectId.value,objectType.value):[]}
async function loadMergeHistory(){mergeHistory.value=projectId.value?await fetchMergeHistory(projectId.value):[]}
async function openPerson(row:any){personVisible.value=true;profile.value=null;try{profile.value=await fetchPersonInformationProfile(projectId.value,row.id);Object.assign(profileForm,profile.value.person,{aliasesText:(profile.value.person.aliases||[]).join('、'),is_public_official:Boolean(profile.value.person.is_public_official)})}catch{ElMessage.error('人员档案加载失败')}}
async function saveProfile(){if(!profile.value)return;savingProfile.value=true;try{profile.value=await updatePersonProfile(projectId.value,profile.value.person.id,{...profileForm,aliases:profileForm.aliasesText});Object.assign(profileForm,profile.value.person,{aliasesText:(profile.value.person.aliases||[]).join('、'),is_public_official:Boolean(profile.value.person.is_public_official)});await loadPeople();ElMessage.success('人员档案已保存')}catch(error){ElMessage.error(axios.isAxiosError(error)?error.response?.data?.detail||'保存失败':'保存失败')}finally{savingProfile.value=false}}
function relationPeriod(row:any){return `${row.valid_from||'起始待核对'} 至 ${row.valid_to||'结束待核对'}`}
function relationStatusLabel(status:string){return status==='verified'?'已核实':status==='excluded'?'已排除':status==='conflict'?'存在冲突':'待核实'}
function openRelation(row:any){relationTarget.value=row;Object.assign(relationForm,{relation_type:row.relation_type||'',valid_from:row.valid_from||'',valid_to:row.valid_to||'',confidence:Number(row.confidence??0.5),information_attribute:row.information_attribute||'fact',verification_status:row.verification_status||'pending',source_text:row.source_text||''});relationVisible.value=true}
async function saveRelation(){if(!relationTarget.value)return;if(relationForm.valid_from&&relationForm.valid_to&&relationForm.valid_from>relationForm.valid_to){ElMessage.warning('关系开始日期不能晚于结束日期');return}relationSaving.value=true;try{await updateEntityRelation(projectId.value,relationTarget.value.id,{...relationForm,valid_from:relationForm.valid_from||null,valid_to:relationForm.valid_to||null});relationVisible.value=false;if(profile.value)await openPerson(profile.value.person);ElMessage.success('关系核对结果已保存')}catch(error){ElMessage.error(axios.isAxiosError(error)?error.response?.data?.detail||'关系保存失败':'关系保存失败')}finally{relationSaving.value=false}}
async function parse(){parsing.value=true;try{const data=await parseEntityText(projectId.value,text.value);batchId.value=data.batch_id;result.value=data.result;ElMessage.success('解析完成，请核对后入库')}catch(error){ElMessage.error(axios.isAxiosError(error)?error.response?.data?.detail||'解析失败':'解析失败')}finally{parsing.value=false}}
async function confirm(){try{const data=await confirmEntities(projectId.value,{batch_id:batchId.value,result:result.value});ElMessage.success(`已写入人员 ${data.inserted.people}、公司 ${data.inserted.companies}、账户 ${data.inserted.accounts}`);batchId.value='';await Promise.all([loadPeople(),loadSupportList()])}catch(error){ElMessage.error(axios.isAxiosError(error)?error.response?.data?.detail||'确认失败':'确认失败')}}
async function previewMerge(){try{mergePreview.value=await fetchMergePreview(projectId.value,'person',mergeSourceId.value,mergeTargetId.value);mergePreviewVisible.value=true}catch{ElMessage.error('无法生成合并预览')}}
async function confirmMerge(){try{await mergeEntities(projectId.value,{entity_type:'person',source_id:mergeSourceId.value,target_id:mergeTargetId.value});mergePreviewVisible.value=false;ElMessage.success('人员已合并，可在历史中撤销');mergeSourceId.value='';mergeTargetId.value='';await Promise.all([loadPeople(),loadMergeHistory()])}catch{ElMessage.error('人员合并失败')}}
async function undoMerge(id:string){try{await undoEntityMerge(projectId.value,id);ElMessage.success('合并已撤销');await Promise.all([loadPeople(),loadMergeHistory()])}catch{ElMessage.error('撤销失败')}}
function ownershipLabel(status:string){return status==='verified'?'已核实':status==='rejected'?'错误归属已排除':status==='unresolved'?'所有人待识别':'待核实，点击处理'}
function openOwnership(row:any){ownershipTarget.value=row;ownershipVisible.value=true}
function openSupport(row:any){if(objectType.value==='account')openOwnership(row)}
async function ownershipUpdated(){await Promise.all([loadPeople(),loadSupportList()]);if(profile.value)await openPerson(profile.value.person)}
async function loadAll(){await Promise.all([loadPeople(),loadSupportList(),loadMergeHistory()])}
onMounted(async()=>{projects.value=await fetchProjects();projectId.value=resolveProjectId(projects.value,route.query.project_id);if(typeof route.query.text==='string'){text.value=route.query.text;workspaceTab.value='intake'}})
watch(()=>route.query.text,value=>{if(typeof value==='string'){text.value=value;workspaceTab.value='intake'}})
watch(projectId,async value=>{rememberProjectId(value);await loadAll()})
</script>

<style scoped>
.page-head{display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:10px}.page-head h2{margin:0 0 7px}.scope-bar{display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid light-dark(#dce5ef, var(--app-border));color:light-dark(#64758b, var(--app-muted));font-size:13px}.scope-bar .el-select{width:360px}.section-tabs:deep(.el-tabs__item){height:48px}.summary-strip,.profile-metrics{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid light-dark(#dce5ef, var(--app-border));margin:12px 0}.summary-strip>div,.profile-metrics>div{padding:14px 16px;border-right:1px solid light-dark(#dce5ef, var(--app-border))}.summary-strip>div:last-child,.profile-metrics>div:last-child{border-right:0}.summary-strip span,.profile-metrics span{display:block;color:light-dark(#77869a, var(--app-muted));font-size:12px}.summary-strip strong,.profile-metrics strong{display:block;margin-top:5px;color:light-dark(#19395d, var(--app-link));font-size:21px}.warning{color:light-dark(#b56a16, var(--app-warning))!important}.list-tools{display:grid;grid-template-columns:minmax(280px,520px) 150px auto;gap:10px;margin-bottom:12px}.person-name{display:grid;gap:3px}.person-name small{color:light-dark(#8794a6, var(--app-muted))}.workspace{display:grid;grid-template-columns:minmax(330px,.8fr) minmax(560px,1.4fr);gap:16px;padding-top:12px}.source-pane,.result-pane{padding:18px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.source-pane h3,.result-head h3{margin:0 0 7px}.notice{margin-top:12px;color:light-dark(#7c899a, var(--app-muted));font-size:13px}.result-head,.support-head{display:flex;align-items:center;justify-content:space-between;gap:12px}.engine-alert,.candidate-box{margin:12px 0}.candidate-box{padding:12px;border-left:3px solid light-dark(#d99425, var(--app-warning));background:light-dark(#fff8ed, var(--app-warning-soft));color:light-dark(#6d532a, var(--app-warning))}.candidate-box div{margin-top:5px}.entity-list{margin-top:12px}.entity-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;padding:12px 0;border-bottom:1px solid light-dark(#e8eef5, var(--app-border))}.cell-label{display:block;margin-bottom:5px;color:light-dark(#75849a, var(--app-muted));font-size:12px}.support-head{justify-content:flex-start;margin:12px 0}.merge-panel{padding-top:14px}.merge-controls{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}.drawer-head{position:sticky;z-index:2;top:0;display:flex;align-items:flex-start;justify-content:space-between;padding:20px 0 15px;background:light-dark(#fff, var(--app-surface));border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.drawer-head h2{margin:3px 0 5px}.drawer-head p{margin:0;color:light-dark(#718197, var(--app-muted))}.eyebrow{color:light-dark(#1768b2, var(--app-link));font-size:12px;font-weight:700}.profile-sheet{padding:0 22px 30px}.profile-form,.relation-form{display:grid;grid-template-columns:1fr 1fr;gap:0 16px;padding-top:10px}.profile-form .span-2,.relation-form .span-2{grid-column:1/-1}.profile-form :deep(.el-date-editor),.profile-form :deep(.el-select),.profile-form :deep(.el-input-number),.relation-form :deep(.el-date-editor),.relation-form :deep(.el-select),.relation-form :deep(.el-input-number){width:100%}.profile-table{margin-top:14px}.preview-lines{display:grid;gap:10px;padding:16px 0}.drawer-loading{padding:24px}@media(max-width:1000px){.workspace{grid-template-columns:1fr}.summary-strip,.profile-metrics{grid-template-columns:repeat(2,1fr)}.summary-strip>div:nth-child(2),.profile-metrics>div:nth-child(2){border-right:0}.list-tools,.profile-form,.relation-form{grid-template-columns:1fr}.profile-form .span-2,.relation-form .span-2{grid-column:auto}}
</style>

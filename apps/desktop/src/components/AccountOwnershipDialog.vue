<template>
  <el-dialog v-model="visible" title="核实账户归属" width="640px" class="ownership-dialog" destroy-on-close @open="prepare">
    <div v-if="account" v-loading="loading" class="ownership-body">
      <el-descriptions :column="2" border>
        <el-descriptions-item label="账户户名">{{ account.account_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="银行">{{ account.bank_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="银行账号" :span="2">{{ account.account_number || '-' }}</el-descriptions-item>
        <el-descriptions-item label="系统拟归属" :span="2"><strong>{{ proposedName }}</strong></el-descriptions-item>
      </el-descriptions>

      <div class="decision-list">
        <button type="button" :class="{active: decision === 'confirm'}" :disabled="!proposedId" @click="decision='confirm'">
          <span class="decision-dot confirm"/><div><strong>确认属于 {{ proposedName }}</strong><small>纳入该人员或公司的全部账户与资金统计</small></div>
        </button>
        <button type="button" :class="{active: decision === 'reassign'}" @click="decision='reassign'">
          <span class="decision-dot reassign"/><div><strong>不属于，指定正确所有人</strong><small>可改派给项目内其他人员或公司，也可新建主体</small></div>
        </button>
        <button type="button" :class="{active: decision === 'exclude'}" @click="decision='exclude'">
          <span class="decision-dot exclude"/><div><strong>不属于，暂时不知道所有人</strong><small>排除当前拟归属对象，后续自动识别不会再次错误匹配</small></div>
        </button>
      </div>

      <div v-if="decision === 'reassign'" class="reassign-panel">
        <el-segmented v-model="targetType" :options="[{label:'人员',value:'person'},{label:'单位组织',value:'company'}]" />
        <el-select v-model="targetId" filterable clearable placeholder="选择已有主体" class="owner-select">
          <el-option v-for="item in targetOptions" :key="item.id" :label="item.display_name" :value="item.id" />
        </el-select>
        <span class="or">或</span>
        <el-input v-model="newOwnerName" :placeholder="targetType === 'person' ? '新建人员姓名' : '新建公司名称'" />
      </div>
      <div v-if="decision !== 'exclude'" class="evidence-panel">
        <div><span>归属开始日期</span><el-date-picker v-model="validFrom" type="date" value-format="YYYY-MM-DD" clearable placeholder="可留空"/></div>
        <div><span>归属结束日期</span><el-date-picker v-model="validTo" type="date" value-format="YYYY-MM-DD" clearable placeholder="可留空"/></div>
        <div><span>核实把握</span><el-input-number v-model="confidence" :min="0" :max="1" :step="0.05" :precision="2"/></div>
        <div class="span-2"><span>核实依据</span><el-input v-model="sourceText" type="textarea" :rows="2" maxlength="500" show-word-limit placeholder="如：开户资料、银行回函、询问笔录及页码"/></div>
      </div>
      <el-input v-if="decision === 'exclude'" v-model="reason" type="textarea" :rows="2" maxlength="200" show-word-limit placeholder="填写排除当前拟归属的依据" />
      <el-alert title="核实结论会同步用于人员资金画像、统计分析、交易对手和关系图，并完整写入操作日志。" type="info" :closable="false" show-icon />
    </div>
    <template #footer>
      <el-button @click="visible=false">暂不处理</el-button>
      <el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submit">保存核实结论</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import axios from 'axios'
import { fetchEntities, updateAccountOwnership } from '../api/projects'

const props = defineProps<{ modelValue: boolean; projectId: string; account: any; proposedOwner?: { entity_type?: string; id?: string; name?: string } | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; updated: [value: any] }>()
const visible = computed({ get: () => props.modelValue, set: value => emit('update:modelValue', value) })
const decision = ref<'confirm'|'reassign'|'exclude'>('confirm')
const targetType = ref<'person'|'company'>('person')
const targetId = ref('')
const newOwnerName = ref('')
const reason = ref('')
const validFrom = ref('')
const validTo = ref('')
const confidence = ref(1)
const sourceText = ref('')
const people = ref<any[]>([])
const companies = ref<any[]>([])
const loading = ref(false)
const saving = ref(false)

const accountId = computed(() => props.account?.account_id || props.account?.id || '')
const proposedType = computed(() => props.proposedOwner?.entity_type || props.account?.owner_entity_type || '')
const proposedId = computed(() => props.proposedOwner?.id || props.account?.owner_entity_id || '')
const proposedName = computed(() => props.proposedOwner?.name || props.account?.owner_name || ownerName(proposedType.value, proposedId.value) || props.account?.account_name || '待识别对象')
const targetOptions = computed(() => targetType.value === 'person' ? people.value : companies.value)
const canSubmit = computed(() => !!accountId.value && (decision.value !== 'confirm' || !!proposedId.value) && (decision.value !== 'reassign' || !!targetId.value || !!newOwnerName.value.trim()) && (!validFrom.value || !validTo.value || validFrom.value <= validTo.value))

function ownerName(type: string, id: string) { return (type === 'person' ? people.value : companies.value).find(item => item.id === id)?.display_name || '' }
async function prepare() {
  const evidence = props.account?.ownership_evidence?.[0] || props.account || {}
  decision.value = proposedId.value ? 'confirm' : 'reassign'; targetType.value = 'person'; targetId.value = ''; newOwnerName.value = ''; reason.value = ''
  validFrom.value = evidence.valid_from || ''; validTo.value = evidence.valid_to || ''; confidence.value = Number(evidence.confidence ?? 1); sourceText.value = evidence.source_text || ''
  if (!props.projectId) return
  loading.value = true
  try { [people.value, companies.value] = await Promise.all([fetchEntities(props.projectId, 'person'), fetchEntities(props.projectId, 'company')]) }
  catch { ElMessage.error('无法加载项目人员和公司') }
  finally { loading.value = false }
}
async function submit() {
  if (!canSubmit.value) return
  saving.value = true
  try {
    const excluded = { excluded_owner_entity_type: proposedType.value || undefined, excluded_owner_entity_id: proposedId.value || undefined }
    const payload = decision.value === 'confirm'
      ? { decision: 'confirm' as const, owner_entity_type: proposedType.value, owner_entity_id: proposedId.value, verification_status: 'verified', valid_from: validFrom.value || undefined, valid_to: validTo.value || undefined, confidence: confidence.value, source_text: sourceText.value.trim() || undefined }
      : decision.value === 'reassign'
        ? { decision: 'reassign' as const, owner_entity_type: targetType.value, owner_entity_id: targetId.value || undefined, owner_name: newOwnerName.value.trim() || undefined, valid_from: validFrom.value || undefined, valid_to: validTo.value || undefined, confidence: confidence.value, source_text: sourceText.value.trim() || undefined, reason: reason.value.trim() || undefined, ...excluded }
        : { decision: 'exclude' as const, reason: reason.value.trim() || undefined, ...excluded }
    const result = await updateAccountOwnership(props.projectId, accountId.value, payload)
    ElMessage.success(decision.value === 'confirm' ? '账户归属已确认' : decision.value === 'reassign' ? '账户已改派给正确所有人' : '已排除错误归属，账户保留为所有人待识别')
    emit('updated', result); visible.value = false
  } catch (error) { ElMessage.error(axios.isAxiosError(error) ? error.response?.data?.detail || '保存核实结论失败' : '保存核实结论失败') }
  finally { saving.value = false }
}
watch(() => props.projectId, () => { people.value=[]; companies.value=[] })
</script>

<style scoped>
.ownership-body{display:grid;gap:16px}.decision-list{display:grid;gap:8px}.decision-list button{display:flex;align-items:flex-start;gap:12px;width:100%;padding:13px 14px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface));text-align:left;cursor:pointer}.decision-list button:hover,.decision-list button.active{border-color:light-dark(#409eff, var(--app-link));background:light-dark(#f3f8ff, var(--app-surface))}.decision-list button:disabled{cursor:not-allowed;opacity:.45}.decision-list strong,.decision-list small{display:block}.decision-list small{margin-top:4px;color:light-dark(#7b8798, var(--app-muted))}.decision-dot{width:10px;height:10px;border-radius:50%;margin-top:5px;background:light-dark(#aab4c2, var(--app-info-soft))}.decision-list button.active .confirm{background:var(--app-positive)}.decision-list button.active .reassign{background:var(--app-link)}.decision-list button.active .exclude{background:var(--app-negative)}.reassign-panel{display:grid;grid-template-columns:auto minmax(180px,1fr) auto minmax(160px,1fr);gap:10px;align-items:center;padding:12px;background:light-dark(#f7f9fc, var(--app-surface));border:1px solid light-dark(#e4eaf2, var(--app-border))}.or{color:light-dark(#8a95a6, var(--app-muted));font-size:12px}
.evidence-panel{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:13px;border:1px solid light-dark(#e2e9f1, var(--app-border));background:light-dark(#f8fafc, var(--app-surface))}.evidence-panel>div>span{display:block;margin-bottom:6px;color:light-dark(#687991, var(--app-muted));font-size:12px}.evidence-panel .span-2{grid-column:1/-1}.evidence-panel :deep(.el-date-editor),.evidence-panel :deep(.el-input-number){width:100%}
</style>

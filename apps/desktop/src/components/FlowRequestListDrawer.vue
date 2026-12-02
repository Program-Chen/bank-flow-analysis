<template>
  <el-drawer :model-value="modelValue" title="待调取银行流水清单" size="72%" class="app-detail-drawer" @update:model-value="$emit('update:modelValue',$event)" @open="load">
    <div class="drawer-scroll-body">
      <el-alert title="用于汇总资金路径中断点账户。材料取得后可先标记为待导入；流水成功解析进入当前项目后，系统会自动办结并继续交叉分析。" type="info" :closable="false"/>
      <div class="request-summary"><span>待调取 <b>{{ pendingCount }}</b></span><span>已调取待导入 <b>{{ obtainedCount }}</b></span><span>已调取并导入项目 <b>{{ importedCount }}</b></span></div>
      <el-table :data="items" border stripe height="calc(100vh - 280px)" v-loading="loading">
        <el-table-column prop="account_name" label="账户名称" min-width="160"/><el-table-column prop="account_number" label="账号" min-width="210"/><el-table-column prop="bank_name" label="开户行" min-width="180"/><el-table-column prop="trace_direction" label="发现位置" width="115"><template #default="{row}">{{ directionLabel(row.trace_direction) }}</template></el-table-column><el-table-column prop="reason" label="需要调取的原因" min-width="280"/><el-table-column prop="status" label="状态" width="190"><template #default="{row}"><el-tag :type="statusTag(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column><el-table-column label="导入结果" min-width="260"><template #default="{row}"><span v-if="row.status==='imported'">{{ row.imported_source_filename || row.imported_account_number }}<template v-if="row.imported_transaction_count"> · {{ row.imported_transaction_count }} 笔</template></span><span v-else>-</span></template></el-table-column><el-table-column label="操作" width="190" fixed="right"><template #default="{row}"><el-button v-if="row.status==='pending'" link type="primary" @click="setStatus(row,'obtained')">已调取</el-button><el-button v-if="row.status!=='imported'&&row.status!=='excluded'" link type="danger" @click="setStatus(row,'excluded')">排除</el-button><span v-if="row.status==='imported'">已自动办结</span></template></el-table-column>
      </el-table>
    </div>
  </el-drawer>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchFlowRequestAccounts, updateFlowRequestAccount } from '../api/projects'
import type { FlowRequestAccount } from '../types/project'
import { apiErrorText } from '../utils/display'
const props=defineProps<{modelValue:boolean;projectId:string}>();const emit=defineEmits<{(e:'update:modelValue',value:boolean):void;(e:'updated'):void}>()
const loading=ref(false),items=ref<FlowRequestAccount[]>([])
const pendingCount=computed(()=>items.value.filter(item=>item.status==='pending').length),obtainedCount=computed(()=>items.value.filter(item=>item.status==='obtained').length),importedCount=computed(()=>items.value.filter(item=>item.status==='imported').length)
function directionLabel(v:string){return v==='source'?'资金来源':v==='destination'?'资金去向':'追踪中断点'}
function statusLabel(v:string){return ({pending:'待调取',obtained:'已调取待导入',imported:'已调取并导入项目',excluded:'已排除'} as any)[v]||v}
function statusTag(v:string){return v==='imported'?'success':v==='excluded'?'info':v==='obtained'?'primary':'warning'}
async function load(){if(!props.projectId)return;loading.value=true;try{items.value=await fetchFlowRequestAccounts(props.projectId)}catch(error){ElMessage.error(apiErrorText(error,'待调取清单加载失败'))}finally{loading.value=false}}
async function setStatus(row:FlowRequestAccount,status:string){try{await updateFlowRequestAccount(props.projectId,row.id,{status});await load();emit('updated');ElMessage.success('清单状态已更新')}catch(error){ElMessage.error(apiErrorText(error,'更新失败'))}}
</script>
<style scoped>.request-summary{display:grid;grid-template-columns:repeat(3,1fr);border:1px solid light-dark(#dce5ef, var(--app-border));margin:12px 0}.request-summary span{padding:12px 15px;border-right:1px solid light-dark(#e2e8f0, var(--app-border));color:light-dark(#65768c, var(--app-muted))}.request-summary span:last-child{border-right:0}.request-summary b{display:block;margin-top:4px;font-size:20px;color:light-dark(#263d5b, var(--app-link))}</style>

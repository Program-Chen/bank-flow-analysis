<template>
  <el-popover trigger="click" placement="bottom-end" :width="420" popper-class="global-task-popper" @show="loadTasks">
    <template #reference>
      <button type="button" class="task-trigger" title="处理任务" aria-label="处理任务">
        <el-icon :class="{ rotating: runningCount }"><Loading v-if="runningCount"/><List v-else/></el-icon>
        <span>处理任务</span><b v-if="runningCount">{{ runningCount }}</b>
      </button>
    </template>
    <div class="task-panel">
      <div class="task-panel-head"><div><strong>处理任务</strong><span>{{ runningCount ? `${runningCount} 项正在执行` : '当前没有正在执行的任务' }}</span></div><el-button circle :icon="Refresh" aria-label="刷新任务" :loading="loading" @click="loadTasks"/></div>
      <div v-if="visibleTasks.length" class="task-list">
        <div v-for="task in visibleTasks" :key="task.id" class="task-item">
          <div class="task-status" :class="task.status"><el-icon><Loading v-if="task.status==='running'"/><CircleCheck v-else-if="task.status==='completed'"/><CircleClose v-else/></el-icon></div>
          <div class="task-content"><div><strong>{{ taskName(task.task_type) }}</strong><span>{{ formatLocalDateTime(task.created_at) }}</span></div><p>{{ task.message || statusName(task.status) }}</p><el-progress v-if="task.status==='running'" :percentage="Number(task.progress||0)" :stroke-width="5" :show-text="false"/><div v-if="task.can_cancel || task.can_retry" class="task-actions"><el-button v-if="task.can_cancel" link type="danger" :loading="actingId===task.id" @click="cancelTask(task)">取消任务</el-button><el-button v-if="task.can_retry" link type="primary" :loading="actingId===task.id" @click="retryTask(task)">重新执行</el-button></div></div>
        </div>
      </div>
      <el-empty v-else description="暂无后台任务" :image-size="44"/>
      <div class="task-panel-footer"><el-button link type="primary" @click="openTaskCenter">查看全部任务</el-button></div>
    </div>
  </el-popover>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CircleCheck, CircleX as CircleClose, ListChecks as List, LoaderCircle as Loading, RefreshCw as Refresh } from '@lucide/vue'
import { cancelBackgroundTask, fetchBackgroundTasks, retryBackgroundTask } from '../api/projects'
import { formatLocalDateTime } from '../utils/datetime'

const router=useRouter()
const tasks=ref<any[]>([])
const loading=ref(false)
const actingId=ref('')
const visibleTasks=computed(()=>tasks.value.slice(0,8))
const runningCount=computed(()=>tasks.value.filter(item=>item.status==='running').length)
let timer:number|undefined
const pollOwnerId=`task-center-${Date.now()}-${Math.random().toString(36).slice(2)}`
const pollLeaseKey='bank-flow-task-poll-lease'

const taskLabels:Record<string,string>={batch_parse:'批量解析',report_excel:'Excel 报告',report_word:'Word 报告',report_pdf:'PDF 报告',ocr:'OCR 识别',analysis_refresh:'分析更新'}
function taskName(value:string){return taskLabels[value]||String(value||'后台任务').replace(/_/g,' ')}
function statusName(value:string){return value==='completed'?'已完成':value==='failed'?'执行失败':value==='cancelled'?'已取消':'正在执行'}
async function loadTasks(){if(loading.value)return;loading.value=true;try{tasks.value=await fetchBackgroundTasks(undefined,20)}catch{/* 后端重启期间保留最后一次任务状态 */}finally{loading.value=false}}
function acquirePollLease():boolean{
  try{
    const now=Date.now()
    const lease=JSON.parse(localStorage.getItem(pollLeaseKey)||'{}') as {owner?:string;expires?:number}
    if(lease.owner&&lease.owner!==pollOwnerId&&Number(lease.expires||0)>now)return false
    localStorage.setItem(pollLeaseKey,JSON.stringify({owner:pollOwnerId,expires:now+(runningCount.value?8000:70000)}))
    return true
  }catch{return true}
}
function schedulePoll(){
  window.clearTimeout(timer)
  const delay=runningCount.value?3000:60000
  timer=window.setTimeout(async()=>{
    if(document.visibilityState==='visible'&&acquirePollLease())await loadTasks()
    schedulePoll()
  },delay)
}
function handleVisibility(){if(document.visibilityState==='visible'){if(acquirePollLease())void loadTasks();schedulePoll()}}
function openTaskCenter(){router.push({path:'/settings',query:{tab:'tasks'}})}
async function cancelTask(task:any){try{await ElMessageBox.confirm('取消后，已经入库的流水会保留，未处理文件不再继续。','取消批量解析',{type:'warning',confirmButtonText:'确认取消',cancelButtonText:'继续执行'})}catch{return}actingId.value=task.id;try{await cancelBackgroundTask(task.id);await loadTasks();ElMessage.success('已取消任务')}catch(error:any){ElMessage.error(error?.response?.data?.detail||'取消失败')}finally{actingId.value=''}}
async function retryTask(task:any){actingId.value=task.id;try{await retryBackgroundTask(task.id);await loadTasks();ElMessage.success('已重新启动批量解析')}catch(error:any){ElMessage.error(error?.response?.data?.detail||'重试失败')}finally{actingId.value=''}}
onMounted(()=>{if(document.visibilityState==='visible'&&acquirePollLease())void loadTasks();schedulePoll();document.addEventListener('visibilitychange',handleVisibility)})
onBeforeUnmount(()=>{window.clearTimeout(timer);document.removeEventListener('visibilitychange',handleVisibility);try{const lease=JSON.parse(localStorage.getItem(pollLeaseKey)||'{}');if(lease.owner===pollOwnerId)localStorage.removeItem(pollLeaseKey)}catch{/* 其他标签页会在租约到期后接管 */}})
</script>

<style scoped>
.task-trigger{display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 10px;border:1px solid light-dark(#d5dfeb, var(--app-border));border-radius:5px;background:light-dark(#fff, var(--app-surface));color:light-dark(#526982, var(--app-muted));cursor:pointer}.task-trigger:hover{border-color:light-dark(#8eb5dc, var(--app-border));color:light-dark(#2468ad, var(--app-link))}.task-trigger b{min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--app-accent);color:var(--app-on-accent);font-size:11px;line-height:18px}.rotating{animation:task-rotate 1.1s linear infinite}.task-panel-head{display:flex;align-items:center;justify-content:space-between;padding-bottom:10px;border-bottom:1px solid light-dark(#e3e9f1, var(--app-border))}.task-panel-head strong,.task-panel-head span{display:block}.task-panel-head span{margin-top:3px;color:light-dark(#8491a3, var(--app-muted));font-size:11px}.task-list{max-height:390px;overflow:auto}.task-item{display:flex;gap:10px;padding:11px 2px;border-bottom:1px solid light-dark(#edf1f5, var(--app-border))}.task-status{display:flex;width:26px;height:26px;align-items:center;justify-content:center;border-radius:50%;background:light-dark(#eef4fa, var(--app-surface));color:light-dark(#4b78a8, var(--app-link))}.task-status.completed{background:light-dark(#e9f6f0, var(--app-success-soft));color:light-dark(#23835f, var(--app-positive))}.task-status.failed,.task-status.cancelled{background:light-dark(#fff0ef, var(--app-danger-soft));color:light-dark(#ce5148, var(--app-negative))}.task-content{min-width:0;flex:1}.task-content>div{display:flex;justify-content:space-between;gap:8px}.task-content strong{color:light-dark(#304761, var(--app-link));font-size:13px}.task-content span{color:light-dark(#939eac, var(--app-muted));font-size:11px}.task-content p{margin:4px 0 6px;color:light-dark(#6f7f92, var(--app-muted));font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.task-actions{justify-content:flex-end!important;margin-top:3px}.task-panel-footer{text-align:right;padding-top:8px}@keyframes task-rotate{to{transform:rotate(360deg)}}
@media(max-width:900px){.task-trigger>span{display:none}}
</style>

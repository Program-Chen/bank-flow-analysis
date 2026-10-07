<template>
  <el-container class="page app-shell" :class="{ 'nav-collapsed': collapsed, 'mobile-nav-open': mobileOpen }">
    <button v-if="mobileOpen" class="nav-scrim" type="button" aria-label="关闭导航" @click="closeMobileNav" />
    <el-aside :width="collapsed && !isMobile ? '64px' : '208px'" class="side" aria-label="主导航">
      <div class="brand">
        <span class="brand-mark" title="银行流水分析"><el-icon><DataLine /></el-icon></span>
        <div v-if="!collapsed || isMobile" class="brand-name"><strong>银行流水分析</strong><small>Bank Flow Analysis</small></div>
        <el-button v-if="isMobile" class="nav-close" :icon="Close" text aria-label="关闭导航" @click="closeMobileNav" />
      </div>
      <el-scrollbar class="nav-scroll">
        <el-menu router :default-active="activeNavigationPath(route.path)" :collapse="collapsed && !isMobile" :collapse-transition="false" class="menu">
          <template v-for="group in navigationGroups" :key="group.label">
            <div v-if="!collapsed || isMobile" class="menu-group">{{ group.label }}</div>
            <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path">
              <el-icon><component :is="icons[item.icon]" /></el-icon><template #title>{{ item.title }}</template>
            </el-menu-item>
          </template>
        </el-menu>
      </el-scrollbar>
      <div v-if="!collapsed || isMobile" class="nav-footer"><el-icon><Monitor /></el-icon><span>本机工作区</span></div>
    </el-aside>
    <el-container class="main-shell" :inert="mobileOpen || undefined">
      <el-header class="topbar">
        <div class="topbar-heading">
          <el-button ref="navToggle" :icon="collapsed || isMobile ? Expand : Fold" text class="nav-toggle" :title="navToggleLabel" :aria-label="navToggleLabel" :aria-expanded="String(isMobile ? mobileOpen : !collapsed)" @click="toggleNav" />
          <span class="route-title">{{ pageTitle(route.path) }}</span>
        </div>
        <div class="topbar-actions"><GlobalTaskCenter /><span class="local-state"><el-icon><Monitor /></el-icon>本机数据</span></div>
      </el-header>
      <el-main class="content"><router-view /></el-main>
    </el-container>
  </el-container>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Close, Connection, DataAnalysis, DataLine, DocumentChecked, Expand, Fold, FolderOpened, List, Monitor, Search, Setting, Share, Tickets, UploadFilled, User, Warning } from '@element-plus/icons-vue'
import GlobalTaskCenter from '../components/GlobalTaskCenter.vue'
import { activeNavigationPath, navigationGroups, pageTitle } from '../utils/navigation'

const route = useRoute()
const icons = { Connection, DataAnalysis, DocumentChecked, FolderOpened, List, Search, Setting, Share, Tickets, UploadFilled, User, Warning }
const collapsed = ref(false)
const isMobile = ref(false)
const mobileOpen = ref(false)
const navToggleLabel = computed(() => isMobile.value ? '打开导航' : collapsed.value ? '展开导航' : '收起导航')
const navToggle = ref<{ $el: HTMLButtonElement }>()
const mobileQuery = window.matchMedia('(max-width: 760px)')

function syncViewport() { isMobile.value = mobileQuery.matches; mobileOpen.value = false }
async function closeMobileNav() { mobileOpen.value = false; await nextTick(); navToggle.value?.$el.focus() }
async function toggleNav() {
  if (!isMobile.value) { collapsed.value = !collapsed.value; return }
  mobileOpen.value = true
  await nextTick()
  document.querySelector<HTMLButtonElement>('.nav-close')?.focus()
}
function handleEscape(event: KeyboardEvent) { if (event.key === 'Escape' && mobileOpen.value) void closeMobileNav() }
watch(() => route.fullPath, () => { mobileOpen.value = false })
onMounted(() => { syncViewport(); mobileQuery.addEventListener('change', syncViewport); window.addEventListener('keydown', handleEscape) })
onBeforeUnmount(() => { mobileQuery.removeEventListener('change', syncViewport); window.removeEventListener('keydown', handleEscape) })
</script>

<style scoped>
.app-shell{height:100dvh;overflow:hidden}.side{display:flex;min-height:0;flex-direction:column;background:#f7f8f8;border-right:1px solid #e1e5e4;flex-shrink:0}.brand{display:flex;flex:0 0 64px;align-items:center;gap:10px;padding:0 16px;border-bottom:1px solid #e1e5e4}.brand-mark{display:flex;width:32px;height:32px;flex:0 0 32px;align-items:center;justify-content:center;border-radius:6px;background:#13756d;color:#fff;font-size:19px}.brand-name{min-width:0}.brand strong,.brand small{display:block;white-space:nowrap}.brand strong{color:#253432;font-size:15px}.brand small{margin-top:3px;color:#7c8785;font-size:10px}.nav-scroll{min-height:0;flex:1}.menu{border-right:0;background:transparent;padding:8px}.menu-group{padding:16px 12px 7px;color:#7c8785;font-size:11px;font-weight:600}.menu :deep(.el-menu-item){height:40px;margin:2px 0;border-radius:4px;color:#465450}.menu :deep(.el-menu-item .el-icon){color:#77837f;font-size:17px}.menu :deep(.el-menu-item:hover){background:#edf0ef}.menu :deep(.el-menu-item.is-active){background:#e2efec;color:#12675f;font-weight:650}.menu :deep(.el-menu-item.is-active .el-icon){color:#12675f}.menu.el-menu--collapse{width:64px;padding:8px 0}.nav-footer{display:flex;align-items:center;gap:8px;padding:14px 20px;border-top:1px solid #e1e5e4;color:#788580;font-size:11px}.main-shell{min-width:0;min-height:0}.topbar{display:flex;height:56px;flex:0 0 56px;align-items:center;justify-content:space-between;gap:16px;padding:0 24px;background:#fff;border-bottom:1px solid #e1e5e4}.topbar-heading{display:flex;align-items:center;gap:10px;min-width:0}.nav-toggle{height:32px;width:32px;padding:0;margin-left:-8px}.route-title{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#586460;font-size:13px}.topbar-actions{display:flex;align-items:center;gap:18px;flex:0 0 auto}.local-state{display:flex;align-items:center;gap:6px;color:#7a8782;font-size:12px}.content{min-width:0;min-height:0;overflow:auto;scrollbar-gutter:stable}.nav-scrim{display:none}.nav-close{margin-left:auto;padding:0;width:28px;height:32px}
@media(max-width:760px){.side{position:fixed;inset:0 auto 0 0;width:256px!important;z-index:2002;visibility:hidden;transform:translateX(-100%);transition:transform .15s ease,visibility .15s}.mobile-nav-open .side{visibility:visible;transform:translateX(0)}.nav-scrim{display:block;position:fixed;inset:0;z-index:2001;border:0;background:rgb(20 30 26 / 35%)}.topbar{padding:0 16px;gap:8px}.topbar-actions{gap:8px}.local-state{display:none}.menu :deep(.el-menu-item){height:44px}.brand{padding:0 16px}}
@media(prefers-reduced-motion:reduce){.side{transition:none}}
</style>

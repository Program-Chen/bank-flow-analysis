<template>
  <el-container class="page app-shell" :class="{ 'nav-collapsed': collapsed, 'mobile-nav-open': mobileOpen }">
    <button v-if="mobileOpen" class="nav-scrim" type="button" aria-label="关闭导航" @click="closeMobileNav" />
    <el-aside :width="collapsed && !isMobile ? '64px' : '240px'" class="side" aria-label="主导航">
      <div class="brand">
        <span class="brand-mark" title="银行流水分析"><el-icon><Activity /></el-icon></span>
        <div v-if="!collapsed || isMobile" class="brand-name"><strong>银行流水分析</strong></div>
        <el-button v-if="isMobile" class="nav-close" :icon="X" text aria-label="关闭导航" @click="closeMobileNav" />
      </div>
      <div class="nav-search">
        <router-link to="/search" aria-label="全文检索" title="全文检索"><Search aria-hidden="true" /><span v-if="!collapsed || isMobile">全文检索</span></router-link>
      </div>
      <el-scrollbar class="nav-scroll">
        <el-menu router :default-active="activeNavigationPath(route.path)" :collapse="collapsed && !isMobile" :collapse-transition="false" class="menu">
          <template v-for="group in navigationGroups" :key="group.label">
            <div v-if="!collapsed || isMobile" class="menu-group">{{ group.label }}</div>
            <el-menu-item v-for="item in group.items.filter(item => item.path !== '/search')" :key="item.path" :index="item.path">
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
          <el-button ref="navToggle" :icon="collapsed || isMobile ? PanelLeftOpen : PanelLeftClose" text class="nav-toggle" :title="navToggleLabel" :aria-label="navToggleLabel" :aria-expanded="String(isMobile ? mobileOpen : !collapsed)" @click="toggleNav" />
          <span class="route-title">{{ pageTitle(route.path) }}</span>
        </div>
        <div class="topbar-actions">
          <GlobalTaskCenter />
        </div>
      </el-header>
      <el-main class="content"><router-view /></el-main>
    </el-container>
  </el-container>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Activity, ChartNoAxesCombined, ClipboardList, FileCheck2, FolderOpen, Handshake, Monitor, Network, PanelLeftClose, PanelLeftOpen, ReceiptText, Search, Settings, TriangleAlert, Upload, UsersRound, X } from '@lucide/vue'
import GlobalTaskCenter from '../components/GlobalTaskCenter.vue'
import { activeNavigationPath, navigationGroups, pageTitle } from '../utils/navigation'
import { useCompactViewport } from '../utils/useCompactViewport'

const route = useRoute()
const icons = {
  Connection: Handshake,
  DataAnalysis: ChartNoAxesCombined,
  DocumentChecked: FileCheck2,
  FolderOpened: FolderOpen,
  List: ClipboardList,
  Search,
  Setting: Settings,
  Share: Network,
  Tickets: ReceiptText,
  UploadFilled: Upload,
  User: UsersRound,
  Warning: TriangleAlert,
}
const collapsed = ref(false)
const isMobile = useCompactViewport()
const mobileOpen = ref(false)
const navToggleLabel = computed(() => isMobile.value ? '打开导航' : collapsed.value ? '展开导航' : '收起导航')
const navToggle = ref<{ $el: HTMLButtonElement }>()
async function closeMobileNav() { mobileOpen.value = false; await nextTick(); navToggle.value?.$el.focus() }
async function toggleNav() {
  if (!isMobile.value) { collapsed.value = !collapsed.value; return }
  mobileOpen.value = true
  await nextTick()
  document.querySelector<HTMLButtonElement>('.nav-close')?.focus()
}
function handleEscape(event: KeyboardEvent) { if (event.key === 'Escape' && mobileOpen.value) void closeMobileNav() }
watch(() => route.fullPath, () => { mobileOpen.value = false })
watch(isMobile, () => { mobileOpen.value = false })
onMounted(() => window.addEventListener('keydown', handleEscape))
onBeforeUnmount(() => window.removeEventListener('keydown', handleEscape))
</script>

<style scoped>
.app-shell { height: 100dvh; overflow: hidden; }
.side {
  display: flex;
  min-height: 0;
  flex-shrink: 0;
  flex-direction: column;
  background: var(--app-sidebar);
  border-right: 1px solid var(--app-border);
}
.brand { display: flex; flex: 0 0 60px; align-items: center; gap: 10px; padding: 0 14px; }
.nav-collapsed:not(.mobile-nav-open) .brand { justify-content: center; padding-inline: 0; }
.brand-mark {
  display: grid;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  place-items: center;
  border-radius: 9px;
  background: var(--app-accent-soft);
  color: var(--app-accent);
  font-size: 19px;
}
.brand-name { min-width: 0; }
.brand strong { display: block; white-space: nowrap; }
.brand strong { color: var(--app-text); font-size: 14px; }
.nav-search { padding: 8px 12px 4px; }
.nav-search a { display: flex; align-items: center; gap: 8px; min-height: 34px; padding: 0 9px; border: 1px solid var(--app-border); border-radius: 6px; color: var(--app-muted); text-decoration: none; }
.nav-search a:hover, .nav-search a.router-link-active { background: var(--app-subtle); color: var(--app-text); }
.nav-collapsed:not(.mobile-nav-open) .nav-search a { justify-content: center; padding-inline: 0; }
.nav-search .lucide { width: 16px; height: 16px; }
.nav-scroll { min-height: 0; flex: 1; }
.menu { border: 0; background: transparent; padding: 0 10px 12px; }
.menu-group { padding: 15px 10px 7px; color: var(--app-muted); font-size: 11px; font-weight: 600; }
.menu :deep(.el-menu-item) { height: 38px; margin: 2px 0; border-radius: 7px; color: var(--app-muted); }
.menu :deep(.el-menu-item .el-icon) { font-size: 18px; }
.menu :deep(.el-menu-item:hover) { background: var(--app-subtle); color: var(--app-text); }
.menu :deep(.el-menu-item.is-active) { background: var(--app-accent-soft); color: var(--app-accent); font-weight: 650; }
.menu.el-menu--collapse { width: 100%; padding: 0 6px; }
.menu.el-menu--collapse :deep(.el-menu-tooltip__trigger) {
  justify-content: center;
  padding-inline: 0;
}
.nav-footer { display: flex; align-items: center; gap: 8px; padding: 14px 18px; border-top: 1px solid var(--app-border); color: var(--app-muted); font-size: 11px; }
.main-shell { min-width: 0; min-height: 0; }
.topbar { display: flex; height: 60px; flex: 0 0 60px; align-items: center; justify-content: space-between; gap: 16px; padding: 0 24px; background: var(--app-canvas); border-bottom: 1px solid var(--app-border); }
.topbar-heading, .topbar-actions { display: flex; align-items: center; gap: 12px; }
.topbar-heading { min-width: 0; }
.topbar-actions { flex: 0 0 auto; }
.nav-toggle { height: 32px; width: 32px; padding: 0; margin-left: -8px; }
.route-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--app-text); font-size: 13px; font-weight: 600; }
.content { min-height: 0; overflow: auto; scrollbar-gutter: stable; }
.nav-scrim { display: none; }
.nav-close { margin-left: auto; padding: 0; width: 28px; height: 32px; }
@media (max-width: 800px) {
  .side { position: fixed; inset: 0 auto 0 0; width: min(280px, 85vw) !important; z-index: 2002; visibility: hidden; transform: translateX(-100%); transition: transform .15s ease, visibility .15s; }
  .mobile-nav-open .side { visibility: visible; transform: translateX(0); }
  .nav-scrim { display: block; position: fixed; inset: 0; z-index: 2001; border: 0; background: rgb(0 0 0 / 50%); }
  .topbar { padding: 0 16px; gap: 8px; }
  .topbar-actions { gap: 8px; }
  .nav-toggle, .nav-close { width: 44px; height: 44px; }
  .menu :deep(.el-menu-item) { height: 44px; }
}
@media (prefers-reduced-motion: reduce) { .side { transition: none; } }
</style>

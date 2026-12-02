<template>
  <div class="metric" :class="tone"><span>{{ label }}</span><strong>{{ value }}</strong></div>
</template>

<script setup lang="ts">
defineProps<{ label: string; value: string; tone?: string }>()
</script>

<style scoped>
.metric{min-width:0;min-height:88px;padding:13px 15px;border:1px solid light-dark(#e1e7e3, var(--app-border));border-radius:4px;background:light-dark(#fff, var(--app-surface))}
.metric span{display:block;margin-bottom:8px;color:light-dark(#75827b, var(--app-muted));font-size:12px}
.metric strong{display:block;color:light-dark(#283631, var(--app-text));font-size:19px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;line-height:1.4}
.metric.income strong{color:light-dark(#21835e, var(--app-positive))}.metric.expense strong{color:light-dark(#cf5551, var(--app-negative))}
@media(max-width:760px){.metric{padding:12px 10px}.metric strong{font-size:16px}}
</style>

<template>
  <div class="metric" :class="tone"><span>{{ label }}</span><strong>{{ value }}</strong></div>
</template>

<script setup lang="ts">
defineProps<{ label: string; value: string; tone?: string }>()
</script>

<style scoped>
.metric{min-width:0;min-height:88px;padding:13px 15px;border:1px solid #e1e7e3;border-radius:4px;background:#fff}
.metric span{display:block;margin-bottom:8px;color:#75827b;font-size:12px}
.metric strong{display:block;color:#283631;font-size:19px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;line-height:1.4}
.metric.income strong{color:#21835e}.metric.expense strong{color:#cf5551}
@media(max-width:760px){.metric{padding:12px 10px}.metric strong{font-size:16px}}
</style>

<template>
  <AAlert
    type="warning"
    show-icon
    class="hallucination-warning"
  >
    <template #message>
      <span class="hw-title">{{ titleText }}</span>
    </template>
    <template #description>
      <ul class="hw-list">
        <li v-for="(w, i) in warnings" :key="i" class="hw-item">{{ formatClinicalText(w, '请复核引用依据') }}</li>
      </ul>
    </template>
  </AAlert>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Alert as AAlert } from 'ant-design-vue'
import { formatClinicalText } from '../../utils/displayLabels'

const props = defineProps<{ warnings: string[] }>()
const titleText = computed(() => {
  const list = props.warnings || []
  if (!list.length) return ''
  const hasAiFail = list.some((w) => /AI结构化生成失败|AI生成超时|规则生成/.test(w))
  const hasCitation = list.some((w) => /可疑引用|不存在于原始数据|evidence/i.test(w))
  if (hasAiFail && !hasCitation) return 'AI 结构化生成失败，已回退规则草稿，请重点复核评估和计划'
  if (hasCitation && hasAiFail) return `检测到 ${list.length} 条生成/引用告警，请重点复核`
  if (hasCitation) return `检测到 ${list.length} 处需要核对的引用，请重点复核`
  return `生成提示 ${list.length} 条，请重点复核`
})
</script>

<style scoped>
.hallucination-warning {
  margin: 8px 0 12px;
  border-radius: var(--card-radius);
}
.hw-title {
  font-weight: 600;
  font-size: 14px;
}
.hw-list {
  margin: 4px 0 0;
  padding-left: 18px;
}
.hw-item {
  font-size: 13px;
  line-height: 1.7;
  color: var(--color-warning);
}

/* ================= Dark Theme Overrides ================= */
:global(html[data-theme='dark']) .hw-item {
  color: var(--warning);
}
</style>


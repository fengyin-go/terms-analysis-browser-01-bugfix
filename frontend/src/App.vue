<template>
  <div class="app-shell">
    <aside class="app-side">
      <h1 class="app-title">合同要素提取台</h1>
      <nav class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.path" :to="item.path" class="nav-item">
          {{ item.label }}
        </RouterLink>
      </nav>
    </aside>
    <main class="app-main">
      <header class="app-head">
        <span class="head-desc">本地命名实体识别模型根据历史标注数据判断合同关键字段，展示判断依据，并将低置信度提取交给人工复核。</span>
      </header>
      <RouterView :key="$route.path" />
    </main>
  </div>
</template>

<script setup lang="ts">
const navItems = [{ label: "运营概览", path: "/" }, { label: "合同登记", path: "/document" }, { label: "字段定义", path: "/fielddef" }, { label: "标注样本", path: "/sample" }, { label: "语料版本", path: "/corpus" }, { label: "模型管理", path: "/model" }, { label: "置信阈值", path: "/threshold" }, { label: "提取结果", path: "/extract" }, { label: "提取依据", path: "/evidence" }, { label: "人工复核", path: "/review" }, { label: "合同来源", path: "/source" }, { label: "验证案例", path: "/verify" }, { label: "混淆分析", path: "/confusion" }, { label: "覆盖评估", path: "/eval_coverage" }, { label: "提取批次", path: "/batch" }, { label: "模型发布", path: "/release" }, { label: "提取报告", path: "/report" }, { label: "纠错记录", path: "/correct" }, { label: "审核交接", path: "/handover" }, { label: "关键词库", path: "/keyword" }, { label: "模式规则", path: "/pattern" }]
</script>

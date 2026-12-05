# ICU UI 测试用例（Playwright）

> BASE=http://127.0.0.1:18000（SSH 隧道）  
> 执行：Windows 侧 playwright 逐页访问并断言 console error=0

| ID | 页面 | 步骤 | 预期 |
|----|------|------|------|
| UI01 | /patients | 打开列表 | 标题=患者总览；在科≥1；卡片渲染；console error=0 |
| UI02 | 患者详情 overview | 点击测试患者 | 有临床摘要/体征/器官；无 undefined；error=0 |
| UI03 | monitoring | 打开实时监测 | 无 Application error；error=0 |
| UI04 | treatment | 打开治疗护理 | 无 crash；error=0 |
| UI05 | alerts | 打开临床预警 | 无 crash；error=0 |
| UI06 | documents | 打开AI文书 | 无 crash；error=0 |
| UI07 | followup | 打开随访 | 无 crash；error=0 |
| UI08 | tool/risk-prediction | 打开风险预测 | 显示风险结论；无 undefined小时；error=0 |
| UI09 | tool/similar-cases | 打开相似病例 | 匹配数/结局/列表；error=0 |
| UI10 | tool/causal-inference | 打开因果推断 | 步骤条渲染；error=0 |
| UI11 | tool/what-if | 打开What-if | 无 crash；error=0 |
| UI12 | tool/evidence | 打开循证 | 无 crash；error=0 |
| UI13 | tool/integrated-risk | 打开综合风险 | 无 crash；error=0 |
| UI14 | tool/decision-assistants | 打开专项决策 | 无 crash；error=0 |
| UI15 | tool/disease-trajectory | 打开病程推演 | 无 crash；error=0 |
| UI16 | 生成查房摘要 | overview点击按钮 | loading后跳转/刷新摘要；error=0 |
| UI17 | WebSocket | 任意页 | 无 ws 403 刷屏 |
| UI18 | 资源 | network | 无连续 404（favicon/vite.svg 已修） |

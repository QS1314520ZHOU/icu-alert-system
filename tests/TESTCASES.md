# ICU Alert System 全模块测试用例

> 环境：137.70 本地（Mongo/Redis/后端 8000）  
> 种子数据：测试患者 `TEST001`（status=admitted）+ 8 例历史出院患者  
> 执行方式：`/root/icu-venv/bin/python /root/icu-alert-system/tests/run_api_tests.py`

## 0. 冒烟与健康

| ID | 模块 | 步骤 | 预期 |
|----|------|------|------|
| S01 | 健康 | GET /health | 200；mongo=ok；redis=ok；status=ok/degraded |
| S02 | 健康 | GET / | 200 HTML |
| S03 | 健康 | GET /vite.svg | 200 image/svg |
| S04 | 静态 | GET /patients | 200 SPA |

## 1. 患者列表（/patients）

| ID | 步骤 | 预期 |
|----|------|------|
| P01 | GET /api/patients?patient_scope=in_dept | 200；含 TEST001 |
| P02 | GET /api/patients | 200；含历史患者 |
| P03 | GET /api/patients/priority?patient_scope=in_dept | 200；data 数组结构 |
| P04 | GET /api/departments | 200；含重症医学科 |

## 2. 患者详情-病情总览

| ID | 步骤 | 预期 |
|----|------|------|
| O01 | GET /api/patients/{id} | 200；name/age/gender |
| O02 | GET clinical-summary | 200；top_problems 长度≥1；evidence 中文优先 |
| O03 | GET alerts | 200；records 数组 |
| O04 | GET bedcard | 200 |
| O05 | GET vitals | 200 |
| O06 | GET vitals/trend?window=24h | 200 |
| O07 | GET vitals/forecast?horizon_hours=6 | 200；series 结构 |
| O08 | 前端 overview 页 | 无 console error；临床摘要/体征/器官区渲染 |

## 3. 实时监测

| ID | 步骤 | 预期 |
|----|------|------|
| M01 | GET vitals/trend?window=6h/12h/24h/48h | 200 |
| M02 | GET labs 相关（若有） | 200 或 404 可接受 |
| M03 | 前端 monitoring 页 | 无 crash；无 console error |

## 4. 治疗与护理

| ID | 步骤 | 预期 |
|----|------|------|
| T01 | GET sepsis-bundle-status | 200 |
| T02 | GET weaning-status | 200 |
| T03 | 前端 treatment 页 | 无 console error；脓毒症/撤机卡片渲染 |

## 5. 临床预警

| ID | 步骤 | 预期 |
|----|------|------|
| A01 | GET /api/alerts/recent?limit=200 | 200 |
| A02 | GET patient alerts | 200 |
| A03 | 前端 alerts 页 | 列表可渲染；无 console error |

## 6. 风险预测

| ID | 步骤 | 预期 |
|----|------|------|
| R01 | GET /api/ai/risk-forecast/{id} | 200 |
| R02 | 返回字段 | calculable/prediction_source/risk_level 存在 |
| R03 | horizon_probabilities | 若有，hours 或 horizon_hours 非空 |
| R04 | 前端 risk-prediction | 显示风险结论；无 undefined 小时；无 console error |

## 7. 综合风险

| ID | 步骤 | 预期 |
|----|------|------|
| I01 | GET /api/ai/integrated-risk/{id} | 200 |
| I02 | 返回 | report 或明确空态 |
| I03 | 前端 integrated-risk | 无 console error |

## 8. 专项决策

| ID | 步骤 | 预期 |
|----|------|------|
| D01 | GET weaning/sepsis/sbt 相关 | 200 |
| D02 | 前端 decision-assistants | 无 console error |

## 9. 相似病例

| ID | 步骤 | 预期 |
|----|------|------|
| C01 | GET similar-case-outcomes?limit=5 | 200 |
| C02 | summary.matched_cases | ≥0 整数 |
| C03 | 若 cases>0 | 含 patient_name/similarity_score/outcome |
| C04 | historical_case_insight | 存在 summary/pattern_bullets |
| C05 | 前端 similar-cases | 匹配数/结局分布/列表渲染；无 console error |

## 10. 因果推断

| ID | 步骤 | 预期 |
|----|------|------|
| F01 | POST causal-analysis {abnormal_finding,outcome} | 200 code=0 |
| F02 | analysis 字段 | ate/att 或 candidate_causes |
| F03 | exposure 映射 | 高剂量升压药→finding_key 有值 |
| F04 | 前端 causal-inference | 走完步骤后 ATE/ATT 非空；无 console error |

## 11. What-if 模拟

| ID | 步骤 | 预期 |
|----|------|------|
| W01 | POST what-if current_baseline | 200；simulation 存在 |
| W02 | simulation 字段 | response_curve/current_state |
| W03 | 前端 what-if | 无 console error |

## 12. 病程推演

| ID | 步骤 | 预期 |
|----|------|------|
| E01 | 复用 risk-forecast 曲线数据 | 200 |
| E02 | 前端 disease-trajectory | 无 console error；无 undefined |

## 13. 循证证据

| ID | 步骤 | 预期 |
|----|------|------|
| V01 | GET knowledge/documents | 200；documents[] |
| V02 | 文档 chunk_count | 有文档时 >0 的数量≥0 且字段存在 |
| V03 | GET knowledge/status | 200 |
| V04 | GET ai/clinical-reasoning | 200 plan 结构 |
| V05 | 前端 evidence | 无 console error |

## 14. AI 文书

| ID | 步骤 | 预期 |
|----|------|------|
| N01 | 前端 documents 页 | 无 console error |
| N02 | 生成查房摘要按钮 | 点击后跳转 overview 并 loading |
| N03 | clinical-summary 刷新 | 200；top_problems 更新 |

## 15. 随访管理

| ID | 步骤 | 预期 |
|----|------|------|
| U01 | followup 相关 API | 200 |
| U02 | 前端 followup | 无 console error |

## 16. 智能分析（患者工具内）

| ID | 步骤 | 预期 |
|----|------|------|
| G01 | POST causal-analysis | 200 |
| G02 | 前端映射 | analysis→causal_chain/risk_factors 显示 |
| G03 | 页内无 console error | 通过 |

## 17. WebSocket / 资源

| ID | 步骤 | 预期 |
|----|------|------|
| X01 | ws 握手 | 无 403（require_token=false） |
| X02 | favicon/vite.svg | 非 404 刷屏 |

## 18. 中文展示

| ID | 步骤 | 预期 |
|----|------|------|
| Z01 | clinical-summary evidence | 优先中文标签（综合风险/恶化概率等） |
| Z02 | 风险预测 horizon | 显示「N小时后」非 undefined |
| Z03 | 患者年龄 | 无「岁岁/月岁」 |

## 通过标准
- 所有 API 用例：HTTP < 400（特殊说明除外）
- 所有页面用例：console error = 0，无页面崩溃文案
- 关键内容断言：相似病例 cases 结构、风险 forecast 字段、中文化

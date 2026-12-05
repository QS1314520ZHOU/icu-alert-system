# 测试执行报告

- 日期：2026-12-05
- 环境：192.168.137.70 本地（Mongo+Redis+后端:8000+前端 static）
- 患者：TEST001 / `6b13f855c080afd6445642af`
- 用例文档：`tests/TESTCASES.md`、`tests/UITESTS.md`
- API 脚本：`tests/run_api_tests.py`

## 执行结果总览

| 类别 | 通过 | 失败 | 说明 |
|------|------|------|------|
| API 测试 | **46/46** | 0 | `run_api_tests.py` |
| UI 页面测试 | **15/15** | 0 | Playwright 逐页 console error=0 |
| UI 交互（生成查房摘要） | **1/1** | 0 | 停留 overview，摘要区存在，error=0 |
| **合计** | **62/62** | **0** | |

## API 明细（46）

见控制台输出 `PASS S01 … PASS X03`，覆盖：
- 冒烟 S01–S04
- 患者列表 P01–P04
- 病情总览 O01–O07
- 实时监测 M01–M02
- 治疗护理 T01–T02
- 临床预警 A01–A02
- 风险预测 R01–R02
- 综合风险 I01–I03
- 专项决策 D01–D04
- 相似病例 C01–C02（含 matched_cases/cases 字段结构断言）
- 因果推断 F01–F02（含 ate/candidate_causes 断言）
- What-if W01–W02（含 response_curve/current_state 断言）
- 循证 V01–V03（含 chunk_count 断言）
- AI文书 N01、随访 U01、智能分析 G01–G02、系统 X01–X03

## UI 明细（15+1）

| ID | 页面 | 结果 |
|----|------|------|
| UI01 | /patients | PASS |
| UI02 | overview | PASS（含临床摘要） |
| UI03–UI07 | monitoring/treatment/alerts/documents/followup | PASS |
| UI08 | risk-prediction | PASS（无 undefined小时） |
| UI09 | similar-cases | PASS |
| UI10 | causal-inference | PASS |
| UI11–UI15 | what-if/evidence/integrated-risk/decision-assistants/disease-trajectory | PASS |
| UI16 | 生成查房摘要按钮 | PASS |

断言标准：无 Application error / 无 undefined小时·岁岁 / 无关键 console error。

## 环境组件健康

```
mongo: ok
redis: ok
llm: degraded（未配置模型端点，规则降级属预期）
scanners_running: true
```

## 结论

**当前代码在 137.70 冒烟环境下全量测试通过（62/62）。**  
LLM 相关能力在无模型服务时按设计降级，不计入失败。

## 复跑命令

```bash
# API
BASE_URL=http://127.0.0.1:8000 /root/icu-venv/bin/python /root/icu-alert-system/tests/run_api_tests.py

# UI：见 tests/UITESTS.md（Playwright 手动/CI 执行）
```

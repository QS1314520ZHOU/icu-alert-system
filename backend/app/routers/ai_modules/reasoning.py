from __future__ import annotations

import logging
import math
from datetime import datetime

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from app import runtime
from app.auth import User, require_patient_access
from app.auth.dependencies import get_current_user, current_user_to_user
from app.config import get_config
from app.alert_engine.scanner_beta_blocker_advisor import BetaBlockerAdvisorScanner
from app.alert_engine.scanner_fibrinolysis_monitor import FibrinolysisMonitorScanner
from app.alert_engine.scanner_integrated_risk_reasoning import IntegratedRiskReasoningScanner
from app.alert_engine.scanner_metabolic_phase_detector import MetabolicPhaseDetectorScanner
from app.alert_engine.scanner_pics_risk import PicsRiskScanner
from app.alert_engine.scanner_prone_position_monitor import PronePositionMonitorScanner
from app.services.clinical_knowledge_graph import ClinicalKnowledgeGraph
from app.services.clinical_reasoning_agent import ClinicalReasoningAgent
from app.utils.serialization import safe_oid, serialize_doc

router = APIRouter()
logger = logging.getLogger("icu-alert")


def _fallback_metabolic_phase_record(patient: dict, patient_id: str, error: str | None = None) -> dict:
    now = datetime.now()
    weight = None
    for key in ("weight", "bodyWeight", "body_weight", "weightKg", "weight_kg"):
        try:
            if patient.get(key):
                weight = float(patient.get(key))
                break
        except Exception:
            continue
    weight = weight if weight and weight > 0 else 60.0
    kcal = [15, 20]
    protein = [0.8, 1.2]
    return {
        "patient_id": patient_id,
        "patient_name": patient.get("name") or "",
        "bed": patient.get("hisBed") or patient.get("bed") or "",
        "dept": patient.get("dept") or patient.get("hisDept") or "",
        "score_type": "metabolic_phase_detector",
        "phase": "insufficient_data",
        "phase_label": "数据不足，需床旁确认",
        "phase_scores": {"ebb": 0, "transition": 0, "anabolic": 0},
        "phase_features": {},
        "nutrition_target": {
            "kcal": kcal,
            "protein": protein,
            "estimated_daily_kcal": [round(weight * kcal[0]), round(weight * kcal[1])],
            "estimated_daily_protein": [round(weight * protein[0], 1), round(weight * protein[1], 1)],
        },
        "nutrition_mismatch": {
            "trigger": False,
            "evidence": ["当前缺少足够的代谢阶段评分数据，暂按保守营养目标展示。"],
            "recommendation": "建议补充/核对体重、乳酸、血糖波动、CRP/前白蛋白、SOFA、血管活性药和近24小时热卡/蛋白供给后重新生成。",
        },
        "state": {"weight_kg": weight, "fallback": True},
        "calc_time": now,
        "updated_at": now,
        "degraded": True,
        "error": error or "metabolic phase scanner returned no record",
        "disclaimer": "仅供临床决策支持，不替代医生判断。",
    }


def _fallback_fibrinolysis_record(patient: dict, patient_id: str, error: str | None = None) -> dict:
    now = datetime.now()
    return {
        "patient_id": patient_id,
        "patient_name": patient.get("name") or "",
        "bed": patient.get("hisBed") or patient.get("bed") or "",
        "dept": patient.get("dept") or patient.get("hisDept") or "",
        "score_type": "fibrinolysis_monitor",
        "assessment": {
            "phenotype": "insufficient_data",
            "score": 0,
            "severity": "low",
            "labs": {
                "d_dimer": None,
                "fdp": None,
                "fibrinogen": None,
                "platelet": None,
                "pt": None,
                "aptt": None,
            },
            "lysis_marker": {"ly30": None, "ml": None},
            "bleeding_context": "unknown",
            "sepsis_context": "unknown",
            "evidence": [
                "当前缺少足够的凝血/纤溶证据，暂不能可靠区分高纤溶、纤溶关闭或混合表型。",
                "建议补充或核对 TEG/ROTEM LY30/ML、D-dimer、FDP、纤维蛋白原、血小板、PT/APTT 及活动性出血/感染背景。",
            ],
            "recommendation": "请结合床旁出血表现、血栓风险、感染/休克状态和动态凝血结果复核；系统仅提示需补充证据，不生成强制医嘱。",
            "safety_notice": "仅供临床决策支持，不替代医生判断。",
        },
        "calc_time": now,
        "updated_at": now,
        "degraded": True,
        "error": error or "fibrinolysis monitor scanner returned no record",
        "disclaimer": "仅供临床决策支持，不替代医生判断。",
    }


VALID_SCALES = {"probability_0_1", "percent_0_100"}


def _validate_scaled_value(value, scale: str | None):
    """校验带量纲的风险值，确保数值在合理范围内。

    - 未知量纲 (None, "unknown", etc.) → 返回 None
    - 超出范围 → 返回 None
    - 非有限数字 → 返回 None
    """
    if value is None:
        return None

    # 明确拒绝未知量纲
    if scale not in VALID_SCALES:
        return None

    try:
        value = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(value):
        return None

    if scale == "probability_0_1" and not 0 <= value <= 1:
        return None

    if scale == "percent_0_100" and not 0 <= value <= 100:
        return None

    return value


def _normalize_organ_scores(organ_scores: dict, default_scale: str = "percent_0_100") -> dict:
    """标准化器官风险分数，确保每个条目都有 score 和 scale 字段。"""
    normalized = {}
    for key, val in organ_scores.items():
        if isinstance(val, dict):
            normalized[key] = {
                **val,
                "score": _validate_scaled_value(val.get("score"), val.get("scale") or default_scale),
                "scale": val.get("scale") or default_scale,
            }
        elif isinstance(val, (int, float)):
            normalized[key] = {
                "score": _validate_scaled_value(val, default_scale),
                "scale": default_scale,
            }
    return normalized


@router.get("/api/ai/risk-forecast/{patient_id}")
async def ai_risk_forecast(
    patient_id: str,
    current_user = Depends(get_current_user),
):
    """患者风险预测接口。

    认证与授权：
    - 匿名请求 → 401 Unauthorized（get_current_user 处理）
    - 用户停用 → 401 Unauthorized
    - 无权访问患者 → 403 Forbidden
    - 无效患者ID → 400 Bad Request
    - 患者不存在 → 404 Not Found
    - 模型不可用 → 200 + calculable=false（非错误，是有意降级）
    - 服务异常 → 503 Service Unavailable
    """
    # 患者访问授权检查（内部会处理 400/401/403/404）
    await require_patient_access(
        current_user=current_user_to_user(current_user),
        patient_id=patient_id,
        permission="patient:risk:view",
    )

    # 验证患者ID格式
    try:
        pid = ObjectId(patient_id)
    except Exception:
        raise HTTPException(status_code=400, detail="无效患者ID")

    # 查询患者
    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        raise HTTPException(status_code=404, detail="患者不存在")

    try:
        forecast = await runtime.alert_engine._build_temporal_risk_forecast(
            patient,
            pid,
            lookback_hours=12,
            horizons=(4, 8, 12),
            include_history=True,
        )
    except Exception as exc:
        logger.error("AI risk forecast error: %s", exc)
        raise HTTPException(status_code=503, detail="风险服务暂时不可用")

    model_meta = forecast.get("model_meta") or {}
    prediction_source = forecast.get("prediction_source") or model_meta.get("prediction_source") or "unknown"

    # ── 量纲标注：明确区分 probability_0_1 和 percent_0_100 ──
    # trained_model 使用 0-1 概率，rule_estimate 使用 0-100 评分
    probability_scale = (
        "probability_0_1" if prediction_source == "trained_model"
        else "percent_0_100" if prediction_source == "rule_estimate"
        else None
    )

    # 引擎内部统一输出 0-1 数值：trained_model 写 current_probability/horizon_probabilities，
    # rule_estimate 写 current_risk_score/future_risk_scores。规则分数按契约换算为 0-100 指数，
    # 否则 0.58 会被当作 0.58% 展示，且 calculable 永远为 false。
    def _rule_to_percent(value):
        if not is_rule_estimate_src or value is None:
            return value
        try:
            num = float(value)
        except (TypeError, ValueError):
            return value
        return round(num * 100, 1) if 0.0 <= num <= 1.0 else num

    is_rule_estimate_src = prediction_source == "rule_estimate"
    if is_rule_estimate_src:
        if forecast.get("current_probability") is None and forecast.get("current_risk_score") is not None:
            forecast["current_probability"] = forecast.get("current_risk_score")
        if not forecast.get("horizon_probabilities") and forecast.get("future_risk_scores"):
            forecast["horizon_probabilities"] = [dict(hp) for hp in forecast.get("future_risk_scores") or [] if isinstance(hp, dict)]

    # 处理 current_probability：禁止 or 0 兜底
    raw_probability = _rule_to_percent(forecast.get("current_probability"))
    current_probability = _validate_scaled_value(raw_probability, probability_scale)

    # 处理 risk_level：禁止 or "low" 兜底
    risk_level = forecast.get("risk_level")
    if not risk_level or risk_level == "unknown":
        risk_level = "unavailable"

    # 计算 calculable：区分模型预测和规则估算
    model_available = model_meta.get("model_available", False)
    is_model_prediction = prediction_source == "trained_model"
    is_rule_estimate = prediction_source == "rule_estimate"

    if is_model_prediction:
        calculable = model_available and current_probability is not None
    elif is_rule_estimate:
        calculable = current_probability is not None
    else:
        calculable = False

    # 为 horizon_probabilities 添加 scale 并校验值
    horizon_probs = forecast.get("horizon_probabilities") or []
    for hp in horizon_probs:
        if isinstance(hp, dict):
            if "scale" not in hp:
                hp["scale"] = probability_scale
            if "probability" in hp:
                hp["probability"] = _validate_scaled_value(_rule_to_percent(hp["probability"]), hp.get("scale"))

    # 为 history_risk_curve / forecast_risk_curve 添加 scale 并校验值
    for curve_key in ("history_risk_curve", "forecast_risk_curve"):
        curve = forecast.get(curve_key) or []
        for point in curve:
            if isinstance(point, dict):
                if "scale" not in point:
                    point["scale"] = probability_scale
                if "probability" in point:
                    point["probability"] = _validate_scaled_value(_rule_to_percent(point["probability"]), point.get("scale"))
                if "value" in point:
                    point["value"] = _validate_scaled_value(_rule_to_percent(point["value"]), point.get("scale"))

    # 为 threshold_bands 添加 scale 并校验值
    threshold_bands = forecast.get("threshold_bands") or []
    for band in threshold_bands:
        if isinstance(band, dict):
            if "scale" not in band:
                band["scale"] = probability_scale
            if "value" in band:
                band["value"] = _validate_scaled_value(band["value"], band.get("scale"))

    # 标准化 organ_risk_scores（处理数字型和字典型）
    # 器官分数为相对强度（按最大值归一化到 0-1），量纲为 probability_0_1
    organ_scores = _normalize_organ_scores(forecast.get("organ_risk_scores") or {}, default_scale="probability_0_1")

    return {
        "code": 0,
        "risk_summary": forecast.get("summary") or "",
        "risk_level": risk_level,
        "current_probability": current_probability,
        "probability_scale": probability_scale,
        "calculable": calculable,
        "is_model_prediction": is_model_prediction,
        "is_rule_estimate": is_rule_estimate,
        "horizon_probabilities": horizon_probs,
        "risk_curve": forecast.get("risk_curve") or [],
        "history_risk_curve": forecast.get("history_risk_curve") or [],
        "forecast_risk_curve": forecast.get("forecast_risk_curve") or [],
        "threshold_bands": threshold_bands,
        "high_risk_zone": forecast.get("high_risk_zone") or {},
        "top_contributors": forecast.get("top_contributors") or [],
        "organ_risk_scores": organ_scores,
        "organ_risk_curves": forecast.get("organ_risk_curves") or {},
        "model_meta": model_meta,
        # ── unified contract fields ──
        "prediction_source": prediction_source,
        "model_available": model_available,
        "model_loaded": model_meta.get("model_loaded", False),
        "model_name": model_meta.get("model_name", ""),
        "model_version": model_meta.get("model_version", ""),
        "model_status": model_meta.get("model_status", ""),
        "local_validation_status": model_meta.get("local_validation_status", ""),
        "calibration_version": model_meta.get("calibration_version", ""),
        "fallback_used": model_meta.get("fallback_used", False),
        "fallback_reason": model_meta.get("fallback_reason", ""),
        "display_label": (
            "模型预测风险" if prediction_source == "trained_model"
            else "规则估算风险" if prediction_source == "rule_estimate"
            else "模型当前不可用" if prediction_source == "unavailable"
            else "风险预测"
        ),
        "safety_notice": (
            "模型预测结果仅供临床决策支持，不替代医生判断"
            if prediction_source == "trained_model"
            else "当前风险指数由临床规则计算，非AI模型预测，仅供临床参考"
            if prediction_source == "rule_estimate"
            else "AI模型当前不可用，系统无法提供模型预测"
            if prediction_source == "unavailable"
            else "预测来源未知，请核实数据来源后使用"
        ),
    }


@router.get("/api/ai/proactive-management/{patient_id}")
async def ai_proactive_management(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh and hasattr(runtime.alert_engine, "_latest_proactive_management_record"):
            record = await runtime.alert_engine._latest_proactive_management_record(str(pid), hours=24)
        if not record:
            plan = await runtime.alert_engine.continuous_risk_assessment(str(pid))
            if not plan:
                return {"code": 0, "plan": None}
            record = await runtime.alert_engine._persist_proactive_management_plan(patient, plan, datetime.now())
        return {"code": 0, "plan": serialize_doc(record)}
    except Exception as exc:
        logger.error("AI proactive management error: %s", exc)
        return {"code": 0, "plan": None, "error": f"主动管理方案生成异常: {str(exc)[:120]}"}


@router.post("/api/ai/proactive-management/{patient_id}/interventions/{intervention_id}/feedback")
async def ai_proactive_management_feedback(patient_id: str, intervention_id: str, payload: dict = Body(default={})):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid}, {"_id": 1})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    record_id = safe_oid((payload or {}).get("record_id"))
    status = str((payload or {}).get("status") or "").strip().lower() or None
    adopted_value = (payload or {}).get("adopted")
    adopted = bool(adopted_value) if isinstance(adopted_value, bool) else None
    note = str((payload or {}).get("note") or "").strip() or None
    actor = str((payload or {}).get("actor") or "").strip() or None

    updated = await runtime.alert_engine.track_intervention_effectiveness(
        str(pid),
        intervention_id,
        record_id=record_id,
        status=status,
        adopted=adopted,
        note=note,
        actor=actor,
    )
    if not updated:
        return {"code": 404, "message": "未找到对应干预记录"}
    return {"code": 0, "record": serialize_doc(updated)}


@router.get("/api/ai/clinical-reasoning/{patient_id}")
async def ai_clinical_reasoning(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid}, {"_id": 1})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "clinical_reasoning_plan"},
                sort=[("calc_time", -1)],
            )
        if not record:
            agent = ClinicalReasoningAgent(
                db=runtime.db,
                config=get_config(),
                alert_engine=runtime.alert_engine,
                rag_service=runtime.ai_rag_service,
                ai_monitor=runtime.ai_monitor,
                ai_handoff_service=runtime.ai_handoff_service,
            )
            record = await agent.generate_individualized_plan(str(pid))
        return {"code": 0, "plan": serialize_doc(record) if record else None}
    except Exception as exc:
        logger.error("AI clinical reasoning error: %s", exc)
        return {"code": 0, "plan": None, "error": f"个体化诊疗推理异常: {str(exc)[:120]}"}


def _ensure_list(value):
    """确保值为列表，否则返回空列表。"""
    return value if isinstance(value, list) else []


def _normalize_causal_chain(value):
    """标准化 causal_chain 字段，兼容旧 MongoDB 结构。"""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("nodes", "chain", "items"):
            if isinstance(value.get(key), list):
                return value[key]
    # 字符串形式的因果链保持原样，前端做降级文本展示
    if isinstance(value, str) and value.strip():
        return value.strip()
    return []


def _normalize_organ_status(value):
    """标准化 organ_status 字段，兼容对象映射格式。"""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [
            {"organ": organ, **(detail if isinstance(detail, dict) else {"status": detail})}
            for organ, detail in value.items()
        ]
    return []


def _normalize_report_schema(report: dict) -> dict:
    """标准化报告 schema，确保所有数组字段为列表。"""
    report["organ_status"] = _normalize_organ_status(report.get("organ_status"))
    report["causal_chain"] = _normalize_causal_chain(report.get("causal_chain"))
    report["top_actions"] = _ensure_list(report.get("top_actions") or report.get("top3_actions"))
    report["evidence"] = _ensure_list(report.get("evidence"))
    report["schema_version"] = "2.0"
    return report


@router.get("/api/ai/integrated-risk/{patient_id}")
async def ai_integrated_risk_report(
    patient_id: str,
    refresh: bool = Query(default=False),
    current_user = Depends(get_current_user),
):
    """综合风险报告接口。

    认证与授权：
    - 匿名请求 → 401 Unauthorized（get_current_user 处理）
    - 用户停用 → 401 Unauthorized
    - 无权访问患者 → 403 Forbidden
    - 无效患者ID → 400 Bad Request
    - 患者不存在 → 404 Not Found
    - AI额度耗尽 → 503 Service Unavailable
    - 服务异常 → 503 Service Unavailable
    - 成功但无报告 → 200 + report=null + status="empty"
    """
    # 患者访问授权检查（内部会处理 400/401/403/404）
    await require_patient_access(
        current_user=current_user_to_user(current_user),
        patient_id=patient_id,
        permission="patient:risk:view",
    )

    # 验证患者ID格式
    try:
        pid = ObjectId(patient_id)
    except Exception:
        raise HTTPException(status_code=400, detail="无效患者ID")

    if runtime.db is None:
        raise HTTPException(status_code=503, detail="数据库服务未就绪")

    patient = await runtime.db.col("patient").find_one({"_id": pid}, {"_id": 1})
    if not patient:
        raise HTTPException(status_code=404, detail="患者不存在")

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("integrated_risk_reports").find_one(
                {"patient_id": str(pid)},
                sort=[("created_at", -1)],
            )
        if not record:
            if runtime.alert_engine is None:
                return {"code": 0, "report": None, "status": "empty", "error": "预警引擎未就绪，无法生成综合风险报告"}
            try:
                scanner = IntegratedRiskReasoningScanner(runtime.alert_engine)
                reports = await scanner.scan(str(pid))
                record = reports[0] if reports else None
            except Exception as scan_exc:
                scan_msg = str(scan_exc).lower()
                # LLM 额度耗尽
                if "429" in scan_msg or "quota" in scan_msg or "rate limit" in scan_msg:
                    # 尝试返回历史报告
                    stale_record = await runtime.db.col("integrated_risk_reports").find_one(
                        {"patient_id": str(pid)},
                        sort=[("created_at", -1)],
                    )
                    if stale_record:
                        normalized = _normalize_report_schema(serialize_doc(stale_record))
                        normalized["stale"] = True
                        normalized["generation_status"] = "llm_quota_exhausted"
                        return {"code": 0, "report": normalized, "status": "stale"}
                    raise HTTPException(
                        status_code=503,
                        detail="AI服务额度不足，暂时无法生成综合风险报告",
                    )
                # 其他扫描异常，尝试返回历史报告
                logger.warning("integrated risk scanner degraded patient_id=%s error=%s", patient_id, str(scan_exc)[:160])
                record = await runtime.db.col("integrated_risk_reports").find_one(
                    {"patient_id": str(pid)},
                    sort=[("created_at", -1)],
                )

        if not record:
            return {"code": 0, "report": None, "status": "empty"}

        normalized = _normalize_report_schema(serialize_doc(record))
        return {"code": 0, "report": normalized}
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("AI integrated risk error: %s", exc)
        raise HTTPException(status_code=503, detail="综合风险服务暂时不可用")


@router.get("/api/ai/metabolic-phase/{patient_id}")
async def ai_metabolic_phase(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "metabolic_phase_detector"},
                sort=[("calc_time", -1)],
            )
        scanner_error = ""
        if not record:
            try:
                scanner = MetabolicPhaseDetectorScanner(runtime.alert_engine)
                await scanner.scan(str(pid))
                record = await runtime.db.col("score").find_one(
                    {"patient_id": str(pid), "score_type": "metabolic_phase_detector"},
                    sort=[("calc_time", -1)],
                )
            except Exception as scan_exc:
                scanner_error = str(scan_exc)[:160]
                logger.warning("metabolic phase scanner degraded patient_id=%s error=%s", patient_id, scanner_error)
        if not record:
            record = _fallback_metabolic_phase_record(patient, str(pid), scanner_error or None)
        return {"code": 0, "record": serialize_doc(record), "error": scanner_error}
    except Exception as exc:
        logger.error("AI metabolic phase error: %s", exc)
        return {
            "code": 0,
            "record": serialize_doc(_fallback_metabolic_phase_record(patient, str(pid), str(exc)[:160])),
            "error": f"代谢阶段检测异常，已展示基础兜底评估: {str(exc)[:120]}",
        }


@router.get("/api/ai/beta-blocker-advisor/{patient_id}")
async def ai_beta_blocker_advisor(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "beta_blocker_advisor"},
                sort=[("calc_time", -1)],
            )
        if not record:
            scanner = BetaBlockerAdvisorScanner(runtime.alert_engine)
            await scanner.scan(str(pid))
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "beta_blocker_advisor"},
                sort=[("calc_time", -1)],
            )
        return {"code": 0, "record": serialize_doc(record) if record else None}
    except Exception as exc:
        logger.error("AI beta blocker advisor error: %s", exc)
        return {"code": 0, "record": None, "error": f"β受体阻滞剂辅助决策异常: {str(exc)[:120]}"}


@router.get("/api/ai/fibrinolysis-monitor/{patient_id}")
async def ai_fibrinolysis_monitor(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "fibrinolysis_monitor"},
                sort=[("calc_time", -1)],
            )
        scanner_error = ""
        if not record:
            try:
                scanner = FibrinolysisMonitorScanner(runtime.alert_engine)
                await scanner.scan(str(pid))
                record = await runtime.db.col("score").find_one(
                    {"patient_id": str(pid), "score_type": "fibrinolysis_monitor"},
                    sort=[("calc_time", -1)],
                )
            except Exception as scan_exc:
                scanner_error = str(scan_exc)[:160]
                logger.warning("fibrinolysis monitor scanner degraded patient_id=%s error=%s", patient_id, scanner_error)
        if not record:
            record = _fallback_fibrinolysis_record(patient, str(pid), scanner_error or None)
        return {"code": 0, "record": serialize_doc(record), "error": scanner_error}
    except Exception as exc:
        logger.error("AI fibrinolysis monitor error: %s", exc)
        return {
            "code": 0,
            "record": serialize_doc(_fallback_fibrinolysis_record(patient, str(pid), str(exc)[:160])),
            "error": f"纤溶功能监测异常，已展示基础兜底评估: {str(exc)[:120]}",
        }


@router.get("/api/ai/prone-position/{patient_id}")
async def ai_prone_position_monitor(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "prone_position_monitor"},
                sort=[("calc_time", -1)],
            )
        if not record:
            scanner = PronePositionMonitorScanner(runtime.alert_engine)
            await scanner.scan(str(pid))
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "prone_position_monitor"},
                sort=[("calc_time", -1)],
            )
        return {"code": 0, "record": serialize_doc(record) if record else None}
    except Exception as exc:
        logger.error("AI prone position monitor error: %s", exc)
        return {"code": 0, "record": None, "error": f"俯卧位治疗监测异常: {str(exc)[:120]}"}


@router.get("/api/ai/pics-risk/{patient_id}")
async def ai_pics_risk(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh:
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "pics_risk_assessment"},
                sort=[("calc_time", -1)],
            )
        if not record:
            scanner = PicsRiskScanner(runtime.alert_engine)
            await scanner.scan(str(pid))
            record = await runtime.db.col("score").find_one(
                {"patient_id": str(pid), "score_type": "pics_risk_assessment"},
                sort=[("calc_time", -1)],
            )
        return {"code": 0, "record": serialize_doc(record) if record else None}
    except Exception as exc:
        logger.error("AI pics risk error: %s", exc)
        return {"code": 0, "record": None, "error": f"PICS 风险预警异常: {str(exc)[:120]}"}


@router.post("/api/ai/causal-analysis/{patient_id}")
async def ai_causal_analysis(patient_id: str, payload: dict = Body(default={})):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}
    patient = await runtime.db.col("patient").find_one({"_id": pid}, {"_id": 1})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    abnormal_finding = str((payload or {}).get("abnormal_finding") or "").strip()
    if not abnormal_finding:
        return {"code": 400, "message": "abnormal_finding不能为空"}

    service = ClinicalKnowledgeGraph(
        db=runtime.db,
        config=get_config(),
        alert_engine=runtime.alert_engine,
        rag_service=runtime.ai_rag_service,
    )
    try:
        service._last_outcome = str((payload or {}).get("outcome") or "mortality")
        result = await service.causal_chain_analysis(str(pid), abnormal_finding)
        return {"code": 0, "analysis": serialize_doc(result) if result else None}
    except Exception as exc:
        logger.error("AI causal analysis error: %s", exc)
        return {"code": 0, "analysis": None, "error": f"因果链分析异常: {str(exc)[:120]}"}


@router.get("/api/ai/intervention-effects")
async def ai_intervention_effects(intervention: str = Query(..., description="干预键名，例如 norepinephrine_high_dose")):
    service = ClinicalKnowledgeGraph(
        db=runtime.db,
        config=get_config(),
        alert_engine=runtime.alert_engine,
        rag_service=runtime.ai_rag_service,
    )
    try:
        result = await service.predict_downstream_effects(intervention)
        return {"code": 0, "prediction": serialize_doc(result)}
    except Exception as exc:
        logger.error("AI intervention effects error: %s", exc)
        return {"code": 0, "prediction": None, "error": f"干预影响预测异常: {str(exc)[:120]}"}


@router.get("/api/ai/nursing-note-signals/{patient_id}")
async def ai_nursing_note_signals(patient_id: str, refresh: bool = Query(default=False)):
    try:
        pid = ObjectId(patient_id)
    except Exception:
        return {"code": 400, "message": "无效患者ID"}

    patient = await runtime.db.col("patient").find_one({"_id": pid})
    if not patient:
        return {"code": 404, "message": "患者不存在"}

    try:
        record = None
        if not refresh and hasattr(runtime.alert_engine, "latest_nursing_note_analysis"):
            record = await runtime.alert_engine.latest_nursing_note_analysis(str(pid), hours=24)
        if not record and hasattr(runtime.alert_engine, "analyze_nursing_notes"):
            record = await runtime.alert_engine.analyze_nursing_notes(patient, str(pid), hours=12, persist=True)
        return {"code": 0, "analysis": serialize_doc(record) if record else None}
    except Exception as exc:
        logger.error("AI nursing note signals error: %s", exc)
        return {"code": 0, "analysis": None, "error": f"护理文本分析异常: {str(exc)[:120]}"}

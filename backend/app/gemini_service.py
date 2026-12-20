import json
import logging
from urllib.parse import quote
from urllib.request import Request, urlopen

from .schemas import Risk
from .config import settings

logger = logging.getLogger(__name__)


def suggest_hs_code(description: str, api_key: str | None) -> dict:
    if not api_key:
        return {"hs_code": None, "confidence": 0, "explanation": "Gemini is not configured; confirm an HS code manually.", "source": "unavailable"}
    try:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        prompt = f'Return only JSON with keys hs_code, confidence, explanation. Suggest the most likely HS product code for this description, but clearly state that a user must confirm it: {description}'
        result = json.loads(genai.GenerativeModel(settings.gemini_model).generate_content(prompt).text.replace("```json", "").replace("```", "").strip())
        if not result.get("hs_code") or not isinstance(result.get("confidence"), (int, float)):
            raise ValueError("Invalid HS response")
        return {**result, "source": "Gemini"}
    except Exception as error:
        logger.warning("Gemini HS-code suggestion failed: %s", error)
        return {"hs_code": None, "confidence": 0, "explanation": "No reliable HS-code suggestion was returned. Confirm the code manually.", "source": "unavailable"}


def classify_news_delay(title: str, api_key: str | None) -> tuple[float, bool]:
    """Return Gemini's bounded news delay estimate and whether it is estimated."""
    if not api_key:
        return 0, True
    try:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        response = genai.GenerativeModel(settings.gemini_model).generate_content(f'Return only JSON {{"delay_days": number}}. Estimate disruption delay from 0 to 14 days for this trade event: {title}')
        value = float(json.loads(response.text.replace("```json", "").replace("```", "").strip())["delay_days"])
        if not 0 <= value <= 14:
            raise ValueError("delay outside allowed range")
        return round(value, 1), True
    except Exception as error:
        logger.warning("Gemini news classification failed: %s", error)
        return 0, True


def explain_plan(plan: dict, api_key: str | None) -> dict:
    """Explain an already-computed plan; Gemini never creates or changes figures."""
    expected = {"total_cost": round(float(plan.get("total_cost", 0)), 2)}
    expected.update({f"{item['name']}_cost": round(float(item["total_cost"]), 2) for item in plan.get("scenarios", [])})
    expected.update({f"{item['name']}_units_short": round(float(item["units_short"]), 2) for item in plan.get("scenarios", [])})
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    try:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        prompt = "Return only plain-language explanation text, with no JSON, markdown fences, or headings. Explain this already-computed order plan. Do not calculate, change, or repeat financial figures. Plan facts: " + json.dumps({"suppliers": sorted({line.get('supplier') for line in plan.get("order_lines", []) if line.get("supplier")}), "shipping_modes": sorted({line.get('shipping_mode') for line in plan.get("order_lines", []) if line.get("shipping_mode")}), "limiting_constraint": plan.get("limiting_constraint"), "scenarios": [{"name": item.get("name"), "units_short": item.get("units_short")} for item in plan.get("scenarios", [])]})
        explanation = genai.GenerativeModel(settings.gemini_model).generate_content(prompt).text.strip()
        explanation = explanation.replace("```text", "").replace("```", "").strip()
        if not explanation:
            raise ValueError("Gemini returned no explanation text")
        return {"explanation": explanation, "figures": expected, "source": "Gemini"}
    except Exception as error:
        logger.error("Gemini plan explanation failed: %s", error)
        raise RuntimeError(f"Gemini plan explanation failed: {error}") from error


def chat_about_risk(risk: dict, message: str, api_key: str | None) -> dict:
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    facts = {
        "product": risk.get("product"),
        "supplier": risk.get("supplier"),
        "route": risk.get("route"),
        "stock_on_hand": risk.get("stock"),
        "daily_sales": risk.get("daily_sales"),
        "days_of_stock": risk.get("days_cover"),
        "supplier_lead_time_days": risk.get("lead_time_days"),
        "signal_delay_days": risk.get("delay_days"),
        "supply_gap_days": risk.get("gap_days"),
        "revenue_at_risk": risk.get("revenue_at_risk"),
        "currency_cost_change": risk.get("currency_cost_change"),
        "currency_cost_change_percent": risk.get("currency_cost_change_percent"),
        "recommended_action": risk.get("recommended_action"),
        "status": risk.get("status"),
        "signals": [{"type": item.get("type"), "detail": item.get("detail")} for item in risk.get("signals", [])],
    }
    prompt = (
        "You are a supply-chain risk analyst speaking to an importer. Return only valid JSON with exactly these keys: "
        "answer (short plain-language answer), recommendation (one short action), evidence (array of short factual strings). "
        "Answer the user's question using only the supplied facts. Do not invent, recalculate, or change any number. "
        "If the facts do not answer the question, say what data is missing. Do not use markdown headings or fences.\n"
        f"User question: {message}\nVerified facts: {json.dumps(facts, default=str)}"
    )
    try:
        model = settings.gemini_model.removeprefix("models/")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent?key={quote(api_key, safe='')}"
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "responseSchema": {"type": "OBJECT", "properties": {"answer": {"type": "STRING"}, "recommendation": {"type": "STRING"}, "evidence": {"type": "ARRAY", "items": {"type": "STRING"}}}, "required": ["answer", "recommendation", "evidence"]}, "temperature": 0.2}}
        request = Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        candidates = payload.get("candidates") or []
        text = (((candidates[0].get("content") or {}).get("parts") or [{}])[0].get("text") if candidates else None)
        if not text:
            raise ValueError(f"Gemini returned no text: {payload.get('promptFeedback') or payload}")
        result = json.loads(text.strip())
        if not isinstance(result.get("answer"), str) or not isinstance(result.get("recommendation"), str) or not isinstance(result.get("evidence", []), list):
            raise ValueError("Gemini returned an invalid chat response")
        return {"answer": result["answer"].strip(), "recommendation": result["recommendation"].strip(), "evidence": [str(item) for item in result.get("evidence", [])][:5], "source": "Gemini"}
    except Exception as error:
        logger.error("Gemini risk chat failed: %s", error)
        raise RuntimeError(f"Gemini risk chat failed: {error}") from error


def _figures_match(actual: dict | None, expected: dict[str, float]) -> bool:
    if not isinstance(actual, dict) or set(actual) != set(expected):
        return False
    try:
        return all(abs(float(actual[key]) - value) <= 0.01 for key, value in expected.items())
    except (TypeError, ValueError):
        return False


def _fallback_explanation(plan: dict) -> str:
    lines = plan.get("order_lines") or []
    supplier_names = sorted({line.get("supplier") for line in lines if line.get("supplier")})
    modes = sorted({str(line.get("shipping_mode")).replace("_", " ") for line in lines if line.get("shipping_mode")})
    scenario_shortages = [float(item.get("units_short", 0) or 0) for item in plan.get("scenarios", [])]
    has_shortage = any(value > 0 for value in scenario_shortages)
    if not lines:
        return "No workable delivery allocation was found. Review supplier availability, capacity, lead times, and budget before approving this plan."
    supplier_text = ", ".join(supplier_names) if supplier_names else "the selected suppliers"
    mode_text = " and ".join(modes) if modes else "available shipping modes"
    constraint = plan.get("limiting_constraint") or "the available planning inputs"
    outcome = "The modeled scenarios include a shortage, so this plan needs review before approval." if has_shortage else "The modeled scenarios cover the expected demand without a shortage."
    return f"This plan uses {supplier_text} and {mode_text} shipping to cover the order. The main limiting factor is {constraint}. {outcome}"

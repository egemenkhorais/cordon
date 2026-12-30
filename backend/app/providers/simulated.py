from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

from .base import BaseLLMProvider, LLMRequest, LLMResponse, estimate_cost, estimate_tokens


class SimulatedLLMProvider(BaseLLMProvider):
    """
    Context-aware, zero-key Hybrid Demo LLM engine.
    Inspects input payloads, tool outputs, and system prompt directives (such as
    custom refund thresholds, strictness flags, or tone overrides) so users can
    live-test DAG routing, schema auto-repair, retries, HITL approvals, and A/B
    prompt evaluations without needing external API keys.
    """

    provider_id = "simulated"

    async def generate(self, req: LLMRequest) -> LLMResponse:
        start = time.perf_counter()
        model = req.model or "cordon-sim-v2"

        if req.simulate_latency:
            await asyncio.sleep(0.14)

        # Optional fault injection to demonstrate resilience (retries + schema self-healing)
        if req.inject_fault == "transient_timeout" and req.attempt == 1:
            raise TimeoutError("Simulated upstream LLM 504 timeout on attempt 1")

        if req.inject_fault == "schema_error" and req.attempt == 1:
            bad_text = '{"incomplete_json": true, "note": "missing required fields on attempt 1"}'
            pt = estimate_tokens(req.system_prompt + req.user_prompt)
            ct = estimate_tokens(bad_text)
            return LLMResponse(
                provider=self.provider_id,
                model=model,
                raw_text=bad_text,
                parsed_json={"incomplete_json": True},
                prompt_tokens=pt,
                completion_tokens=ct,
                cost_usd=estimate_cost(model, pt, ct),
                latency_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        task = (req.agent_task or "").lower()
        payload = req.context_state.get("input", {})
        sys_lower = req.system_prompt.lower()

        if task == "ticket_classifier":
            output = self._classify_ticket(payload, sys_lower)
        elif task == "refund_decision":
            output = self._decide_refund(req.context_state, sys_lower)
        elif task == "support_response_drafter":
            output = self._draft_support_response(req.context_state, sys_lower)
        elif task == "invoice_extractor":
            output = self._extract_invoice(payload)
        elif task == "ap_variance_analyzer":
            output = self._analyze_ap_variance(req.context_state, sys_lower)
        elif task == "vendor_dispute_drafter":
            output = self._draft_vendor_dispute(req.context_state)
        elif task == "icp_scorer":
            output = self._score_lead(req.context_state, sys_lower)
        elif task == "proposal_drafter":
            output = self._draft_proposal(req.context_state, sys_lower)
        else:
            output = self._generic_response(req)

        raw_text = json.dumps(output, indent=2)
        pt = estimate_tokens(req.system_prompt + "\n" + req.user_prompt)
        ct = estimate_tokens(raw_text)
        return LLMResponse(
            provider=self.provider_id,
            model=model,
            raw_text=raw_text,
            parsed_json=output,
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=estimate_cost(model, pt, ct),
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    def _extract_threshold(self, sys_lower: str, default: float) -> float:
        m = re.search(r"(?:under|<=|<|threshold|limit|cap)[^0-9]{0,12}\$?(\d+(?:\.\d+)?)", sys_lower)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
        return default

    def _classify_ticket(self, payload: dict[str, Any], sys_lower: str) -> dict[str, Any]:
        message = str(payload.get("message", "")).lower()
        subject = str(payload.get("subject", "")).lower()
        combined = f"{subject} {message}"

        intent = "general_inquiry"
        if any(k in combined for k in ("refund", "money back", "chargeback", "return", "damaged", "defective", "overcharged", "double charged")):
            intent = "refund_request"
        elif any(k in combined for k in ("cancel", "unsubscribe", "stop billing")):
            intent = "cancellation"
        elif any(k in combined for k in ("outage", "down", "error 500", "crash", "cannot login", "broken")):
            intent = "technical_incident"
        elif any(k in combined for k in ("invoice", "receipt", "billing", "tax")):
            intent = "billing_inquiry"

        sentiment = "neutral"
        urgency = "medium"
        if any(k in combined for k in ("furious", "unacceptable", "lawyer", "sue", "scam", "terrible", "chargeback", "immediately", "asap", "urgent")):
            sentiment = "negative"
            urgency = "high"
        elif any(k in combined for k in ("thanks", "love", "appreciate", "great")):
            sentiment = "positive"
            urgency = "low"

        amount_match = re.search(r"\$(\d+(?:,\d{3})*(?:\.\d{1,2})?)", combined)
        claimed_amount = float(amount_match.group(1).replace(",", "")) if amount_match else float(payload.get("claimed_amount", 0) or 0)

        confidence = 0.94 if intent != "general_inquiry" else 0.78
        if "conservative" in sys_lower or "strict" in sys_lower:
            confidence = round(max(0.65, confidence - 0.04), 2)

        return {
            "intent": intent,
            "sentiment": sentiment,
            "urgency": urgency,
            "claimed_amount": claimed_amount,
            "confidence": confidence,
            "summary": f"Classified as {intent} ({sentiment} sentiment, {urgency} urgency).",
        }

    def _decide_refund(self, state: dict[str, Any], sys_lower: str) -> dict[str, Any]:
        cls = state.get("classify_intent", {})
        crm = state.get("crm_lookup", {})
        rag = state.get("policy_rag", {})

        intent = cls.get("intent", "general_inquiry")
        order_amount = float(crm.get("order_total", cls.get("claimed_amount", 0)) or 0)
        tier = str(crm.get("customer_tier", "standard")).lower()
        days_since = int(crm.get("days_since_purchase", 10))
        fraud_score = float(crm.get("fraud_risk_score", 0.1))
        auto_limit = self._extract_threshold(sys_lower, 100.0)
        strict_mode = "strict" in sys_lower or "always escalate vip" in sys_lower

        if fraud_score >= 0.75:
            route = "escalate_security"
            rationale = f"Elevated fraud risk score ({fraud_score:.2f}) exceeds automated handling threshold."
            confidence = 0.95
            approved_amount = 0.0
        elif intent == "refund_request":
            if days_since > 30 and tier != "enterprise":
                route = "hitl_approval"
                rationale = f"Order is {days_since} days old (outside 30-day self-service window); requires human exception approval."
                confidence = 0.89
                approved_amount = order_amount
            elif order_amount > auto_limit or (strict_mode and tier == "enterprise"):
                route = "hitl_approval"
                rationale = f"Refund amount (${order_amount:.2f}) exceeds autonomous cap (${auto_limit:.2f}); routing to HITL manager approval."
                confidence = 0.92
                approved_amount = order_amount
            else:
                route = "auto_refund"
                rationale = f"Eligible under Policy {rag.get('top_policy_id', 'POL-REF-01')}: within 30 days and under ${auto_limit:.2f} auto-approval limit."
                confidence = 0.96
                approved_amount = order_amount
        elif intent == "technical_incident" and cls.get("urgency") == "high":
            route = "escalate_security"
            rationale = "High-urgency production technical incident requires Tier-2 engineering escalation."
            confidence = 0.91
            approved_amount = 0.0
        else:
            route = "auto_resolve"
            rationale = "Standard support inquiry eligible for automated policy-grounded response."
            confidence = 0.90
            approved_amount = 0.0

        return {
            "route": route,
            "approved_amount": round(approved_amount, 2),
            "confidence": confidence,
            "policy_citations": rag.get("citations", ["POL-REF-01"]),
            "rationale": rationale,
            "auto_approval_cap_used": auto_limit,
        }

    def _draft_support_response(self, state: dict[str, Any], sys_lower: str) -> dict[str, Any]:
        payload = state.get("input", {})
        crm = state.get("crm_lookup", {})
        decision = state.get("refund_decision", {})
        approval = state.get("hitl_approval", {})

        customer_name = crm.get("customer_name") or payload.get("customer_name", "Valued Customer")
        order_id = crm.get("order_id") or payload.get("order_id", "your recent order")
        amount = decision.get("approved_amount", 0.0)
        route = decision.get("route", "auto_resolve")

        tone = "concise and executive" if "concise" in sys_lower else "warm and empathetic"

        if approval.get("decision") == "approved":
            body = (
                f"Hi {customer_name},\n\n"
                f"Good news — our support specialist reviewed and approved your refund of ${amount:.2f} "
                f"for order {order_id}. The credit has been posted to your original payment method "
                f"and will appear within 3-5 business days.\n\nBest regards,\nCordon Support Operations"
            )
            action = "refund_issued_after_hitl"
        elif route == "auto_refund":
            body = (
                f"Hi {customer_name},\n\n"
                f"We sincerely apologize for the trouble with order {order_id}. Per our Instant Resolution Policy, "
                f"we have automatically issued a full refund of ${amount:.2f} back to your original payment method.\n\n"
                f"Best regards,\nCordon Automated Support"
            )
            action = "instant_refund_issued"
        elif route == "escalate_security":
            body = (
                f"Hi {customer_name},\n\n"
                f"Thank you for reaching out regarding {order_id}. We have prioritized your case and routed it "
                f"to our Senior Resolution & Security Team (SLA: under 2 hours).\n\nBest regards,\nCordon Trust & Safety"
            )
            action = "escalated_tier2"
        else:
            body = (
                f"Hi {customer_name},\n\n"
                f"Thanks for contacting us about {order_id}. Based on our policy documentation, "
                f"your account is in good standing and no further action is needed on your end. "
                f"Please reply if you have any follow-up questions!\n\nBest regards,\nCordon Support"
            )
            action = "auto_replied"

        return {
            "subject": f"Re: {payload.get('subject', f'Update on {order_id}')}",
            "body": body,
            "tone": tone,
            "action_taken": action,
            "citations": decision.get("policy_citations", []),
        }

    def _extract_invoice(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_text = str(payload.get("raw_invoice_text", ""))
        inv_num = payload.get("invoice_number")
        if not inv_num:
            m = re.search(r"INV-\d{4}-\d+", raw_text)
            inv_num = m.group(0) if m else "INV-2026-0000"

        po_num = payload.get("po_number")
        if not po_num:
            m = re.search(r"PO-\d{4}-\d+", raw_text)
            po_num = m.group(0) if m else "PO-2026-0000"

        total_amount = payload.get("invoice_total")
        if total_amount is None:
            m = re.search(r"Total:\s*\$?([\d,]+\.\d{2})", raw_text, re.IGNORECASE)
            total_amount = float(m.group(1).replace(",", "")) if m else 0.0

        qty = payload.get("billed_quantity")
        if qty is None:
            m = re.search(r"Qty:\s*(\d+)", raw_text, re.IGNORECASE)
            qty = int(m.group(1)) if m else 1

        return {
            "invoice_number": inv_num,
            "po_number": po_num,
            "vendor_name": payload.get("vendor_name", "Unknown Vendor"),
            "vendor_iban": payload.get("vendor_iban", ""),
            "currency": payload.get("currency", "USD"),
            "invoice_total": float(total_amount),
            "billed_quantity": int(qty),
            "line_items": payload.get("line_items", []),
            "extraction_confidence": 0.97,
        }

    def _analyze_ap_variance(self, state: dict[str, Any], sys_lower: str) -> dict[str, Any]:
        ext = state.get("extract_invoice", {})
        erp = state.get("erp_3way_lookup", {})

        inv_total = float(ext.get("invoice_total", 0))
        po_total = float(erp.get("po_total", 0))
        billed_qty = int(ext.get("billed_quantity", 0))
        received_qty = int(erp.get("grn_received_quantity", 0))
        vendor_iban = str(ext.get("vendor_iban", ""))
        erp_iban = str(erp.get("approved_vendor_iban", ""))
        duplicate = bool(erp.get("duplicate_invoice_found", False))

        tolerance_pct = 2.0
        m = re.search(r"(\d+(?:\.\d+)?)%\s*(?:tolerance|variance)", sys_lower)
        if m:
            tolerance_pct = float(m.group(1))

        price_variance = round(inv_total - po_total, 2)
        variance_pct = round((abs(price_variance) / po_total * 100.0), 2) if po_total > 0 else 100.0
        qty_variance = billed_qty - received_qty
        iban_mismatch = bool(vendor_iban and erp_iban and vendor_iban != erp_iban)

        findings: list[str] = []
        if duplicate:
            findings.append("Duplicate invoice number already posted in ERP ledger.")
        if iban_mismatch:
            findings.append(f"BANK FRAUD ALERT: Invoice IBAN ({vendor_iban}) differs from ERP master IBAN ({erp_iban}).")
        if qty_variance != 0:
            findings.append(f"Quantity mismatch: invoiced {billed_qty} units vs {received_qty} received on GRN.")
        if variance_pct > tolerance_pct:
            findings.append(f"Price variance of ${price_variance:+.2f} ({variance_pct:.2f}%) exceeds {tolerance_pct:.1f}% policy tolerance.")

        if duplicate or iban_mismatch:
            route = "block_fraud"
            risk_level = "critical"
        elif findings:
            route = "hitl_finance_review"
            risk_level = "high"
        else:
            route = "auto_post_erp"
            risk_level = "low"
            findings.append("3-Way Match passed (Invoice == PO == Goods Receipt within policy tolerance).")

        return {
            "route": route,
            "risk_level": risk_level,
            "price_variance_usd": price_variance,
            "price_variance_pct": variance_pct,
            "quantity_variance": qty_variance,
            "iban_mismatch": iban_mismatch,
            "duplicate_detected": duplicate,
            "findings": findings,
            "confidence": 0.96,
        }

    def _draft_vendor_dispute(self, state: dict[str, Any]) -> dict[str, Any]:
        ext = state.get("extract_invoice", {})
        var = state.get("variance_analyzer", {})
        findings_bullets = "\n".join(f"- {f}" for f in var.get("findings", []))
        return {
            "recipient": f"billing@{ext.get('vendor_name', 'vendor').lower().replace(' ', '')}.com",
            "subject": f"Action Required: Discrepancy on Invoice {ext.get('invoice_number')} (PO {ext.get('po_number')})",
            "email_body": (
                f"Hello {ext.get('vendor_name')} Accounts Receivable,\n\n"
                f"Our automated 3-way reconciliation flagged the following discrepancies on invoice "
                f"{ext.get('invoice_number')} referencing {ext.get('po_number')}:\n{findings_bullets}\n\n"
                f"Please issue a corrected invoice or credit memo so we can release payment.\n\n"
                f"Regards,\nAccounts Payable Automation"
            ),
            "status": "dispute_drafted",
        }

    def _score_lead(self, state: dict[str, Any], sys_lower: str) -> dict[str, Any]:
        payload = state.get("input", {})
        enr = state.get("enrich_company", {})

        employees = int(enr.get("employee_count", payload.get("employees", 25)))
        budget = float(payload.get("estimated_budget_usd", 0) or 0)
        use_case = str(payload.get("use_case", "")).lower()
        funding = str(enr.get("funding_stage", "Seed"))

        score = 25
        if employees >= 500:
            score += 35
        elif employees >= 100:
            score += 22
        elif employees >= 25:
            score += 10

        if budget >= 50000:
            score += 30
        elif budget >= 15000:
            score += 18
        elif budget >= 5000:
            score += 8

        if any(k in use_case for k in ("erp", "automation", "agent", "workflow", "compliance", "ai", "enterprise")):
            score += 15

        if funding in ("Series B", "Series C", "Public"):
            score += 10

        score = min(100, score)
        enterprise_threshold = self._extract_threshold(sys_lower, 75.0)

        if score >= enterprise_threshold:
            route = "enterprise_fast_track"
            segment = "Enterprise"
        elif score >= 45:
            route = "self_serve_nurture"
            segment = "Mid-Market / PLG"
        else:
            route = "disqualify"
            segment = "Unqualified"

        return {
            "icp_score": score,
            "segment": segment,
            "route": route,
            "confidence": 0.93,
            "key_signals": [
                f"Headcount: {employees} employees ({funding})",
                f"Budget: ${budget:,.0f}",
                f"Tech stack fit: {', '.join(enr.get('tech_stack', ['Python', 'Cloud']))}",
            ],
        }

    def _draft_proposal(self, state: dict[str, Any], sys_lower: str) -> dict[str, Any]:
        payload = state.get("input", {})
        enr = state.get("enrich_company", {})
        score = state.get("icp_scorer", {})
        company = enr.get("company_name") or payload.get("company", "Prospective Partner")
        return {
            "company": company,
            "segment": score.get("segment", "Enterprise"),
            "recommended_plan": "Enterprise Multi-Agent Suite (Dedicated VPC + SSO + Custom Guardrails)"
            if score.get("route") == "enterprise_fast_track"
            else "Growth Self-Serve Workspace",
            "slack_ae_brief": f"Hot {score.get('segment')} lead: {company} (ICP {score.get('icp_score')}/100) — {payload.get('use_case', 'AI Automation')}.",
            "proposal_outline": [
                f"Tailored Architecture for {company} integrating {', '.join(enr.get('tech_stack', ['ERP', 'CRM'])[:3])}",
                "30-Day Proof-of-Value with Automated Eval Benchmarks & Guardrail SLA",
                "Human-in-the-Loop Governance & Audit Compliance",
            ],
            "tone": "consultative" if "consultative" in sys_lower else "direct",
        }

    def _generic_response(self, req: LLMRequest) -> dict[str, Any]:
        return {
            "summary": f"Processed node task with model {req.model or 'cordon-sim-v2'}.",
            "confidence": 0.9,
            "route": "default",
        }

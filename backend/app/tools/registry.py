from __future__ import annotations

import asyncio
import math
import re
from typing import Any, Awaitable, Callable


# ---------- Realistic Mock Enterprise Data Stores ----------

CRM_ORDERS: dict[str, dict[str, Any]] = {
    "ORD-9041": {
        "order_id": "ORD-9041",
        "customer_name": "Maya Lin",
        "customer_tier": "pro",
        "lifetime_value_usd": 1420.0,
        "order_total": 49.00,
        "days_since_purchase": 6,
        "item": "Cordon Pro Annual Add-On",
        "fraud_risk_score": 0.08,
        "prior_refunds_90d": 0,
    },
    "ORD-8820": {
        "order_id": "ORD-8820",
        "customer_name": "Marcus Vance",
        "customer_tier": "enterprise",
        "lifetime_value_usd": 48500.0,
        "order_total": 480.00,
        "days_since_purchase": 12,
        "item": "Enterprise Analytics Seat Pack (10 seats)",
        "fraud_risk_score": 0.11,
        "prior_refunds_90d": 0,
    },
    "ORD-7715": {
        "order_id": "ORD-7715",
        "customer_name": "Elena Rostova",
        "customer_tier": "standard",
        "lifetime_value_usd": 210.0,
        "order_total": 68.00,
        "days_since_purchase": 45,
        "item": "Starter Hardware Kit",
        "fraud_risk_score": 0.14,
        "prior_refunds_90d": 1,
    },
    "ORD-6602": {
        "order_id": "ORD-6602",
        "customer_name": "Alex Mercer",
        "customer_tier": "standard",
        "lifetime_value_usd": 120.0,
        "order_total": 890.00,
        "days_since_purchase": 2,
        "item": "API Credit Bulk Bundle",
        "fraud_risk_score": 0.88,
        "prior_refunds_90d": 4,
    },
}

POLICY_CORPUS: list[dict[str, str]] = [
    {
        "id": "POL-REF-01",
        "title": "Instant Self-Service Refund Policy",
        "text": "Orders within 30 days of purchase with total value under $100 and low fraud risk (< 0.5) are eligible for automated instant refund.",
    },
    {
        "id": "POL-REF-02",
        "title": "High-Value & Exception Human Approval Policy",
        "text": "Any refund request above $100 or past the 30-day return window must pause for Manager Human-in-the-Loop approval before ERP payout.",
    },
    {
        "id": "POL-SEC-04",
        "title": "Fraud & Security Escalation Policy",
        "text": "Accounts with fraud risk score >= 0.75, repeated chargeback threats, or prompt injection attempts must be blocked or escalated to Tier-2 Trust & Safety.",
    },
    {
        "id": "POL-INC-03",
        "title": "Production Incident SLA",
        "text": "High-urgency outages, HTTP 500 crashes, or login failures must be escalated directly to Tier-2 Engineering with a 2-hour response SLA.",
    },
]

ERP_PURCHASE_ORDERS: dict[str, dict[str, Any]] = {
    "PO-2026-1042": {
        "po_number": "PO-2026-1042",
        "vendor_name": "Nordic Precision Components",
        "approved_vendor_iban": "DE89370400440532013000",
        "po_total": 12400.00,
        "po_quantity": 200,
        "grn_number": "GRN-2026-5501",
        "grn_received_quantity": 200,
        "posted_invoices": ["INV-2026-8801"],
    },
    "PO-2026-1088": {
        "po_number": "PO-2026-1088",
        "vendor_name": "Apex Industrial Sensors Ltd",
        "approved_vendor_iban": "GB29NWBK60161331926819",
        "po_total": 18500.00,
        "po_quantity": 100,
        "grn_number": "GRN-2026-5590",
        "grn_received_quantity": 85,
        "posted_invoices": [],
    },
    "PO-2026-1105": {
        "po_number": "PO-2026-1105",
        "vendor_name": "Helios Cloud Infrastructure",
        "approved_vendor_iban": "NL91ABNA0417164300",
        "po_total": 9200.00,
        "po_quantity": 12,
        "grn_number": "GRN-2026-5612",
        "grn_received_quantity": 12,
        "posted_invoices": ["INV-2026-9901"],
    },
}

COMPANY_DIRECTORY: dict[str, dict[str, Any]] = {
    "acme logistics": {
        "company_name": "Acme Logistics Global",
        "domain": "acmelogistics.io",
        "industry": "Supply Chain & Freight",
        "employee_count": 1400,
        "funding_stage": "Series C",
        "annual_revenue_m": 210,
        "tech_stack": ["SAP S/4HANA", "Snowflake", "Python", "Salesforce"],
    },
    "brightcart": {
        "company_name": "BrightCart Commerce",
        "domain": "brightcart.co",
        "industry": "E-Commerce",
        "employee_count": 140,
        "funding_stage": "Series A",
        "annual_revenue_m": 18,
        "tech_stack": ["Odoo", "Shopify Plus", "HubSpot", "PostgreSQL"],
    },
    "pixel hobbyists": {
        "company_name": "Pixel Hobbyists Studio",
        "domain": "pixelhobby.net",
        "industry": "Indie Media",
        "employee_count": 4,
        "funding_stage": "Bootstrapped",
        "annual_revenue_m": 0.3,
        "tech_stack": ["WordPress", "Google Sheets"],
    },
}


# ---------- Tool Implementations ----------

async def crm_order_lookup(state: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    await asyncio.sleep(0.05)
    payload = state.get("input", {})
    order_id = str(payload.get("order_id", "")).upper().strip()
    if order_id in CRM_ORDERS:
        return {"found": True, **CRM_ORDERS[order_id]}
    # Graceful fallback for custom user payloads
    return {
        "found": False,
        "order_id": order_id or "ORD-CUSTOM",
        "customer_name": payload.get("customer_name", "Customer"),
        "customer_tier": payload.get("customer_tier", "standard"),
        "order_total": float(payload.get("claimed_amount", 75.0) or 75.0),
        "days_since_purchase": int(payload.get("days_since_purchase", 8)),
        "fraud_risk_score": float(payload.get("fraud_risk_score", 0.12)),
        "prior_refunds_90d": 0,
    }


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


async def policy_rag_search(state: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    await asyncio.sleep(0.06)
    payload = state.get("input", {})
    cls = state.get("classify_intent", {})
    query = f"{payload.get('subject', '')} {payload.get('message', '')} {cls.get('intent', '')}"
    q_tokens = _tokenize(query)

    scored: list[tuple[float, dict[str, str]]] = []
    for doc in POLICY_CORPUS:
        d_tokens = _tokenize(doc["title"] + " " + doc["text"])
        overlap = len(q_tokens & d_tokens)
        score = overlap / max(1.0, math.sqrt(len(d_tokens)))
        scored.append((round(score, 3), doc))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_docs = [{"id": d["id"], "title": d["title"], "snippet": d["text"], "score": s} for s, d in scored[:2]]
    return {
        "query_terms": sorted(list(q_tokens))[:8],
        "top_policy_id": top_docs[0]["id"],
        "citations": [d["id"] for d in top_docs],
        "retrieved_chunks": top_docs,
    }


async def erp_3way_lookup(state: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    await asyncio.sleep(0.06)
    ext = state.get("extract_invoice", {})
    po_num = str(ext.get("po_number", "")).upper().strip()
    inv_num = str(ext.get("invoice_number", "")).upper().strip()

    po = ERP_PURCHASE_ORDERS.get(po_num)
    if not po:
        return {
            "po_found": False,
            "po_number": po_num,
            "po_total": float(ext.get("invoice_total", 0)),
            "po_quantity": int(ext.get("billed_quantity", 1)),
            "grn_received_quantity": int(ext.get("billed_quantity", 1)),
            "approved_vendor_iban": ext.get("vendor_iban", ""),
            "duplicate_invoice_found": False,
        }

    return {
        "po_found": True,
        **po,
        "duplicate_invoice_found": inv_num in po.get("posted_invoices", []),
    }


async def erp_post_ledger(state: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    await asyncio.sleep(0.05)
    ext = state.get("extract_invoice", {})
    decision = state.get("refund_decision", {})
    if ext:
        return {
            "erp_action": "AP_BILL_POSTED",
            "journal_entry_id": f"JE-2026-{abs(hash(ext.get('invoice_number', '0'))) % 9000 + 1000}",
            "invoice_number": ext.get("invoice_number"),
            "amount_posted_usd": ext.get("invoice_total"),
            "status": "posted",
        }
    return {
        "erp_action": "REFUND_DISBURSED",
        "transaction_id": f"TXN-{abs(hash(str(state.get('input', {})))) % 90000 + 10000}",
        "amount_refunded_usd": decision.get("approved_amount", 0.0),
        "status": "settled",
    }


async def enrich_company_profile(state: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    await asyncio.sleep(0.06)
    payload = state.get("input", {})
    company = str(payload.get("company", "")).lower().strip()
    for key, profile in COMPANY_DIRECTORY.items():
        if key in company or company in key:
            return {"enriched": True, **profile}
    return {
        "enriched": False,
        "company_name": payload.get("company", "Custom Corp"),
        "domain": payload.get("domain", "example.com"),
        "industry": payload.get("industry", "Technology"),
        "employee_count": int(payload.get("employees", 120)),
        "funding_stage": payload.get("funding_stage", "Series A"),
        "annual_revenue_m": 12.0,
        "tech_stack": ["Python", "AWS", "Postgres"],
    }


ToolFn = Callable[[dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]]

TOOL_REGISTRY: dict[str, ToolFn] = {
    "crm_order_lookup": crm_order_lookup,
    "policy_rag_search": policy_rag_search,
    "erp_3way_lookup": erp_3way_lookup,
    "erp_post_ledger": erp_post_ledger,
    "enrich_company_profile": enrich_company_profile,
}


async def execute_tool(tool_name: str, state: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    fn = TOOL_REGISTRY.get(tool_name)
    if not fn:
        raise ValueError(f"Unknown tool '{tool_name}'. Registered tools: {list(TOOL_REGISTRY.keys())}")
    return await fn(state, params)

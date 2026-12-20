"use client";

import { useEffect, useState } from "react";
import { decidePlan, explainPlan, getOrders, solvePlan } from "@/lib/api";
import "./plans.css";
import Sidebar from "../components/Sidebar";

const money = (value) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value || 0);

export default function PlansPage() {
  const [orders, setOrders] = useState([]), [selected, setSelected] = useState(""), [budget, setBudget] = useState("");
  const [plan, setPlan] = useState(null), [busy, setBusy] = useState(false), [notice, setNotice] = useState(null);
  const notify = (type, text) => { setNotice({ type, text }); window.setTimeout(() => setNotice(null), 4500); };

  useEffect(() => { getOrders().then((items) => { setOrders(items); const requested = new URLSearchParams(window.location.search).get("order_id"); const selectedOrder = items.find((item) => item.id === requested) || items[0]; if (selectedOrder) setSelected(selectedOrder.id); }).catch((error) => notify("error", error.message)); }, []);
  async function solve(event) { event.preventDefault(); if (!selected) return notify("error", "Select an open order first."); setBusy(true); try { setPlan(await solvePlan({ order_id: selected, budget: budget ? Number(budget) : undefined })); notify("success", "Plan calculated."); } catch (error) { notify("error", error.message); } finally { setBusy(false); } }
  async function explain() { setBusy(true); try { setPlan(await explainPlan(plan.id)); notify("success", "Plan explanation ready."); } catch (error) { notify("error", error.message); } finally { setBusy(false); } }
  async function decide(decision) { if (decision === "Approved" && !window.confirm("Approve this plan? The supplier email will be sent and a calendar reminder will be created.")) return; setBusy(true); try { const result = await decidePlan(plan.id, decision); setPlan(result.plan); notify(result.action?.status === "failed" ? "warning" : "success", result.action?.status === "failed" ? "Plan saved, but the external action failed." : `Plan ${decision.toLowerCase()}.`); } catch (error) { notify("error", error.message); } finally { setBusy(false); } }

  return <main className="app-shell"><Sidebar /><div className="page-content plans-page"><div className="page-heading"><div><p className="eyebrow">Order planning</p><h1>Build a plan you can act on.</h1></div></div>{notice && <div className={`notice ${notice.type}`}>{notice.text}</div>}<section className="setup-panel solve-panel"><form className="solve-form" onSubmit={solve}><label className="field"><span>Open order<b>*</b></span><select value={selected} onChange={(event) => setSelected(event.target.value)} required><option value="">Select an order</option>{orders.map((order) => <option key={order.id} value={order.id}>{order.product} · {order.supplier}</option>)}</select></label><label className="field"><span>Budget <small>(optional)</small></span><input type="number" min="0" value={budget} onChange={(event) => setBudget(event.target.value)} placeholder="No limit" /></label><button className="primary-button small" disabled={busy || !orders.length}>{busy ? "Calculating..." : plan ? "Rebuild plan" : "Build plan"}</button></form>{!orders.length && <p className="form-hint">Create an open order in Setup before building a plan.</p>}</section>{plan && <PlanResult plan={plan} busy={busy} explain={explain} decide={decide} />}</div></main>;
}

function PlanResult({ plan, busy, explain, decide }) {
  const lines = plan.order_lines || [];
  const purchaseCost = lines.reduce((total, line) => total + Number(line.total_cost || 0), 0);
  const worstShortage = Math.max(0, ...(plan.scenarios || []).map((scenario) => Number(scenario.units_short || 0)));
  const shortagePenalty = Math.max(0, Number(plan.total_cost || 0) - purchaseCost);
  const hasShortage = worstShortage > 0;
  const suppliers = new Set(lines.map((line) => line.supplier)).size;
  return <section className="plan-result">
    <div className="plan-header"><div><div className="plan-title"><h2>Recommended plan</h2><span className={`plan-pill ${hasShortage ? "infeasible" : plan.status}`}>{hasShortage ? "shortage" : plan.status}</span></div><p className="muted">Review the allocation before approving it.</p></div><span className={`approval-status ${plan.approval_status}`}>{plan.approval_status}</span></div>
    <div className="plan-summary"><div><span>Purchase cost</span><strong>${money(purchaseCost)}</strong></div><div><span>Shortage</span><strong className={hasShortage ? "summary-danger" : ""}>{money(worstShortage)} units</strong></div><div><span>Shortage penalty</span><strong>${money(shortagePenalty)}</strong></div><div><span>Suppliers used</span><strong>{suppliers}</strong></div></div>
    {hasShortage && <div className="plan-warning">This plan leaves {money(worstShortage)} units short in the worst modeled scenario. Review the budget or supplier capacity before approving it.</div>}
    <h3>Delivery plan</h3><div className="plan-table"><table><thead><tr><th>Supplier</th><th>Order week</th><th>Arrival week</th><th>Quantity</th><th>Shipping</th><th>Cost</th></tr></thead><tbody>{lines.length ? lines.map((line, index) => <tr key={index}><td><strong>{line.supplier}</strong></td><td>{line.week}</td><td>{line.arrival_week ?? "-"}</td><td>{line.quantity}</td><td className="mode">{line.shipping_mode}</td><td>${money(line.total_cost)}</td></tr>) : <tr><td colSpan="6">No workable delivery allocation was found.</td></tr>}</tbody></table></div>
    {plan.scenarios?.length > 0 && <><h3>Disruption outcomes</h3><div className="scenario-grid">{plan.scenarios.map((scenario) => <div className="scenario-card" key={scenario.name}><span>{scenario.name}</span><strong>${money(scenario.total_cost)}</strong><small className={scenario.units_short ? "scenario-danger" : ""}>{scenario.units_short ? `${money(scenario.units_short)} units short` : "No shortage"}</small></div>)}</div></>}
    <div className="explanation-box"><div className="explanation-heading"><h3>Why this plan?</h3></div>{plan.explanation ? <><p>{plan.explanation}</p><button className="plan-explain-button" onClick={explain} disabled={busy}>{busy ? "Refreshing..." : "Refresh explanation"}</button></> : <button className="plan-explain-button" onClick={explain} disabled={busy}>{busy ? "Preparing explanation..." : "Explain this plan"}</button>}</div>
    {plan.approval_status === "pending" && <div className="plan-actions"><span>Approve to send the supplier email and create the calendar reminder.</span><div className="decision-buttons"><button className="plan-approve" onClick={() => decide("Approved")} disabled={busy}>{busy ? "Saving..." : "Approve and send"}</button><button className="plan-defer" onClick={() => decide("Deferred")} disabled={busy}>Decide later</button><button className="plan-reject" onClick={() => decide("Rejected")} disabled={busy}>Reject</button></div></div>}
  </section>;
}

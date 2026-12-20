"use client";

import { useEffect, useState } from "react";
import { analyzeSourcing, confirmHsCode, getProducts, suggestHsCode } from "@/lib/api";
import "./sourcing.css";
import Sidebar from "../components/Sidebar";

const money = (value) => value == null ? "-" : new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value);

export default function SourcingPage() {
  const [products, setProducts] = useState([]);
  const [form, setForm] = useState({ product_id: "", destination_country: "KEN", origin_countries: "CHN, IND, ARE", freight_estimates: "" });
  const [hsCode, setHsCode] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [hsBusy, setHsBusy] = useState(false);
  const [notice, setNotice] = useState(null);

  const notify = (type, text) => {
    setNotice({ type, text });
    window.setTimeout(() => setNotice(null), 4500);
  };

  useEffect(() => {
    getProducts().then(setProducts).catch((error) => notify("error", error.message));
  }, []);

  const selectedProduct = products.find((product) => product.id === form.product_id);
  const update = (event) => setForm((current) => ({ ...current, [event.target.name]: event.target.value }));

  function selectProduct(event) {
    const product = products.find((item) => item.id === event.target.value);
    setForm((current) => ({ ...current, product_id: event.target.value }));
    setHsCode(product?.hs_code || "");
  }

  async function suggestCode() {
    if (!selectedProduct) return notify("error", "Select a product first.");
    setHsBusy(true);
    try {
      const response = await suggestHsCode(selectedProduct.name);
      if (response.hs_code) setHsCode(response.hs_code);
      notify(response.hs_code ? "success" : "warning", response.hs_code ? "Check the suggested code, then confirm it." : response.explanation);
    } catch (error) {
      notify("error", error.message);
    } finally {
      setHsBusy(false);
    }
  }

  async function confirmCode() {
    if (!selectedProduct || !hsCode) return notify("error", "Enter or suggest an HS code first.");
    setHsBusy(true);
    try {
      const updated = await confirmHsCode(selectedProduct.id, hsCode);
      setProducts((current) => current.map((item) => item.id === updated.id ? updated : item));
      notify("success", "Product code confirmed.");
    } catch (error) {
      notify("error", error.message);
    } finally {
      setHsBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (!selectedProduct?.hs_code_confirmed) return notify("error", "Confirm the product code before comparing countries.");
    const origins = form.origin_countries.split(",").map((item) => item.trim().toUpperCase()).filter(Boolean);
    if (!origins.length) return notify("error", "Enter at least one origin country.");
    setBusy(true);
    try {
      const freight = Object.fromEntries(form.freight_estimates.split(",").filter(Boolean).map((item) => { const [country, value] = item.split(":"); return [country.trim().toUpperCase(), Number(value)]; }));
      const analysis = await analyzeSourcing({ product_id: form.product_id, destination_country: form.destination_country.toUpperCase(), origin_countries: origins, freight_estimates: freight });
      setResult(analysis);
      notify("success", "Sourcing comparison completed.");
    } catch (error) {
      notify("error", error.message);
    } finally {
      setBusy(false);
    }
  }

  return <main className="app-shell"><Sidebar /><div className="page-content sourcing-page">
    <div className="page-heading"><div><p className="eyebrow">Sourcing analysis</p><h1>Compare where to buy.</h1></div></div>
    {notice && <div className={`notice ${notice.type}`}>{notice.text}</div>}
    <section className="setup-panel sourcing-panel">
      <form className="sourcing-form" onSubmit={submit}>
        <label className="field"><span>Product<b>*</b></span><select name="product_id" value={form.product_id} onChange={selectProduct} required><option value="">Select product</option>{products.map((product) => <option key={product.id} value={product.id}>{product.name}</option>)}</select></label>
        <label className="field"><span>Destination country<b>*</b></span><input name="destination_country" value={form.destination_country} onChange={update} placeholder="KEN" maxLength="3" required /></label>
        <label className="field wide"><span>Origin countries<b>*</b></span><input name="origin_countries" value={form.origin_countries} onChange={update} placeholder="CHN, IND, ARE" required /></label>
        {selectedProduct && <div className={`hs-confirmation ${selectedProduct.hs_code_confirmed ? "confirmed" : "pending"}`}><div><strong>Product code</strong><span>{selectedProduct.hs_code_confirmed ? `Confirmed: ${selectedProduct.hs_code}` : "Confirm the HS code to compare trade data."}</span></div>{!selectedProduct.hs_code_confirmed && <div className="hs-actions"><input value={hsCode} onChange={(event) => setHsCode(event.target.value)} placeholder="HS code" /><button type="button" className="secondary" onClick={suggestCode} disabled={hsBusy}>{hsBusy ? "Working..." : "Suggest"}</button><button type="button" className="primary-button small" onClick={confirmCode} disabled={hsBusy || !hsCode}>Confirm</button></div>}</div>}
        <details className="optional-input"><summary>Optional freight estimates</summary><label className="field wide"><span>Freight cost per unit</span><input name="freight_estimates" value={form.freight_estimates} onChange={update} placeholder="CHN:2, IND:3, ARE:4" /></label></details>
        <div className="sourcing-submit"><button className="primary-button small" disabled={busy || !selectedProduct?.hs_code_confirmed}>{busy ? "Comparing..." : "Compare countries"}</button></div>
      </form>
    </section>
    {result && <Result analysis={result} />}
  </div></main>;
}

function Result({ analysis }) {
  return <section className="setup-panel sourcing-result"><div className="result-heading"><div><h2>Country comparison</h2><p>{analysis.product_name} · HS {analysis.hs_code} · destination {analysis.destination_country}</p></div></div>{analysis.concentration_warning && <div className="notice warning">{analysis.concentration_warning}</div>}{analysis.warnings?.length > 0 && <div className="notice warning">Some provider data was unavailable. Review the warnings before choosing a country.</div>}<div className="backup-line"><strong>Suggested backup countries:</strong> {analysis.backup_countries?.length ? analysis.backup_countries.join(", ") : "No complete comparison available"}</div><div className="table-wrap"><table><thead><tr><th>Country</th><th>Estimated landed cost</th><th>On-time score</th><th>Estimated total cost</th></tr></thead><tbody>{analysis.rankings.map((item) => <tr key={item.country}><td><strong>{item.country}</strong></td><td>{money(item.landed_cost)}</td><td>{money(item.on_time_score)}</td><td className="best-cost">{money(item.adjusted_cost)}</td></tr>)}</tbody></table></div><p className="source-note">Costs are estimates.</p></section>;
}

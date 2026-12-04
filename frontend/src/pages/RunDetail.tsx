import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { normalizeCompareText } from "../compareText";

type Stage = {
  stage: number;
  name: string;
  status: string;
  gate?: string;
  error?: string;
  duration_ms?: number;
};

type RuleResult = {
  rule_id: string;
  description: string;
  status: string;
  evidence: string;
  auto_fixed?: boolean;
};

type ComparisonTable = {
  columns: string[];
  rows: Array<{ dimension: string; values: string[] }>;
  choose_if?: string[];
  claim_ids?: string[];
};

type Draft = {
  title: string;
  overview: Array<{ text: string; claim_ids: string[] }>;
  features: Array<{ feature: string; benefit: string; claim_ids: string[] }>;
  specifications: Array<{ attribute: string; value: string; claim_ids: string[] }>;
  faqs: Array<{ question: string; answer: string; claim_ids: string[] }>;
  comparison?: ComparisonTable | null;
  site_benefits: Array<{ text: string; claim_ids: string[] }>;
  gaps_addressed?: string[];
  word_count?: number;
};

function isPerfectForHeading(feature: string): boolean {
  return /^\s*perfect for:?\s*$/i.test(feature || "");
}

export default function RunDetail() {
  const { id } = useParams();
  const runId = Number(id);
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!runId) return;
    let alive = true;
    const load = () =>
      api.getRun(runId)
        .then((d) => { if (alive) setData(d); })
        .catch((e) => { if (alive) setError(String(e)); });
    load();
    const t = setInterval(load, 2500);
    return () => { alive = false; clearInterval(t); };
  }, [runId]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  const run = data.run as {
    id: number; url: string; status: string; current_stage: number;
    identity_class?: string; cost_usd: number; input_tokens: number; output_tokens: number;
    released: boolean; error?: string;
    rewrite_policy?: {
      default: string; title: string; overview: string; features: string; specifications: string;
    } | null;
  };
  const stages = (data.stages as Stage[]) || [];
  const compliance = data.compliance as {
    disposition: string; passed: number; failed: number; flagged: number;
    rules_evaluated: number; results: RuleResult[]; notes?: string[];
  } | null;
  const draft = data.draft as Draft | null;
  const ledger = data.fact_ledger as { claims?: Array<{ claim_id: string; statement: string; status: string; claim_type: string }>; gaps?: string[]; verified_count?: number } | null;
  const usage = (data.usage as Array<{ role: string; provider: string; model: string; cost_usd: number; input_tokens: number; output_tokens: number }>) || [];
  const changeReport = data.change_report as {
    summary?: string;
    rewrite_policy?: {
      default: string; title: string; overview: string; features: string; specifications: string;
    };
    requested_rewrite_policy?: {
      default: string; title: string; overview: string; features: string; specifications: string;
    };
    fallbacks?: Array<{
      section: string; requested: string; effective: string; reason: string;
    }>;
    omitted_unverified?: Array<{
      section: string; attribute: string; baseline_value: string; reason: string;
    }>;
    consolidated_baseline?: Array<{
      section: string; attribute: string; baseline_value: string; reason: string;
    }>;
    retention?: Array<{
      section: string; concept: string; status: string; reason?: string; baseline_excerpt?: string;
    }>;
    sections?: Array<{
      section: string;
      intensity?: string | null;
      baseline: string;
      draft: string;
      baseline_unavailable?: boolean;
      requested_intensity?: string | null;
    }>;
    changes?: Array<{
      section: string; category: string; summary: string; before?: string; after?: string; claim_ids?: string[];
    }>;
  } | null;
  const policy = changeReport?.rewrite_policy || run.rewrite_policy;
  const fallbacks = changeReport?.fallbacks || [];
  const omittedUnverified = changeReport?.omitted_unverified || [];
  const consolidatedBaseline = changeReport?.consolidated_baseline || [];
  const retentionItems = changeReport?.retention || [];
  const unjustifiedDeletions = retentionItems.filter((r) => r.status === "deleted_unjustified");
  const fallbackSections = new Set(fallbacks.map((f) => f.section));

  function downloadJson() {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `ccr-run-${run.id}.json`;
    a.click();
  }

  function downloadMarkdown() {
    if (!draft) return;
    const featureLines = (draft.features || []).flatMap((f, i) => {
      if (isPerfectForHeading(f.feature)) {
        return i === 0 ? ["Perfect for:"] : ["", "Perfect for:"];
      }
      // Blank line between items to match baseline Features spacing
      return i === 0 ? [`- **${f.feature}** — ${f.benefit}`] : ["", `- **${f.feature}** — ${f.benefit}`];
    });
    const lines = [
      `# ${draft.title}`,
      "",
      "## Overview",
      ...(draft.overview || []).map((b) => b.text),
      "",
      "## Features",
      ...featureLines,
      "",
      "## Specifications",
      ...(draft.specifications || []).map((s) => `- ${s.attribute}: ${s.value}`),
      "",
      "## FAQs",
      ...(draft.faqs || []).map((q) => `### ${q.question}\n${q.answer}`),
      "",
      ...(draft.comparison
        ? [
            "## How it compares",
            `| ${(draft.comparison.columns || []).join(" | ")} |`,
            `| ${(draft.comparison.columns || []).map(() => "---").join(" | ")} |`,
            ...(draft.comparison.rows || []).map(
              (row) => `| ${row.dimension} | ${(row.values || []).join(" | ")} |`
            ),
            "",
            ...((draft.comparison.choose_if || []).map((line, i) => `- ${draft.comparison!.columns[i] || "Column"}: ${line}`)),
            "",
          ]
        : []),
      "## Site benefits",
      ...(draft.site_benefits || []).map((b) => `- ${b.text}`),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `ccr-run-${run.id}.md`;
    a.click();
  }

  return (
    <div>
      <p className="muted"><Link to="/">← Runs</Link></p>
      <h1>Run #{run.id}</h1>
      <p className="lede mono">{run.url}</p>

      <div className="panel">
        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
          <span className={`badge ${run.status}`}>{run.status}</span>
          {run.identity_class && <span className="badge">{run.identity_class}</span>}
          {run.released && <span className="badge released">released</span>}
          <span className="mono muted">${run.cost_usd.toFixed(4)} · {run.input_tokens + run.output_tokens} tokens</span>
        </div>
        {policy && (
          <p className="muted" style={{ marginTop: 12 }}>
            Effective rewrite: default <span className="badge">{policy.default}</span>
            {" · "}title <span className="badge">{policy.title}</span>
            {" · "}overview <span className="badge">{policy.overview}</span>
            {" · "}features <span className="badge">{policy.features}</span>
            {" · "}specs <span className="badge">{policy.specifications}</span>
          </p>
        )}
        {fallbacks.length > 0 && (
          <div className="error" style={{ marginTop: 12 }}>
            <strong>Baseline unavailable — defaulted to heavy:</strong>
            <ul style={{ margin: "8px 0 0", paddingLeft: 18 }}>
              {fallbacks.map((f) => (
                <li key={f.section}>
                  <span className="mono">{f.section}</span>: requested {f.requested}, effective {f.effective}
                  {" "}({f.reason.replace(/_/g, " ")})
                </li>
              ))}
            </ul>
          </div>
        )}
        {run.error && <p className="error" style={{ marginTop: 12 }}>{run.error}</p>}
        <div className="timeline">
          {stages.map((s) => (
            <div key={s.stage} className={`step-pill ${s.status}`}>
              {s.stage}. {s.name} · {s.status}
              {s.duration_ms != null ? ` · ${s.duration_ms}ms` : ""}
            </div>
          ))}
        </div>
        <div style={{ marginTop: 12, display: "flex", gap: 8 }}>
          <button type="button" className="secondary" onClick={downloadJson}>Download JSON</button>
          <button type="button" className="secondary" onClick={downloadMarkdown} disabled={!draft}>Download Markdown</button>
        </div>
      </div>

      {changeReport && (
        <div className="panel">
          <h2>Change report</h2>
          {changeReport.summary && <p>{changeReport.summary}</p>}
          {fallbacks.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <h3 style={{ marginTop: 0 }}>Intensity fallbacks</h3>
              <table>
                <thead>
                  <tr><th>Section</th><th>Requested</th><th>Effective</th><th>Reason</th></tr>
                </thead>
                <tbody>
                  {fallbacks.map((f) => (
                    <tr key={f.section}>
                      <td className="mono">{f.section}</td>
                      <td><span className="badge">{f.requested}</span></td>
                      <td><span className="badge fail">{f.effective}</span></td>
                      <td>{f.reason.replace(/_/g, " ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {omittedUnverified.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <h3 style={{ marginTop: 0 }}>Omitted baseline specifications</h3>
              <p className="muted" style={{ marginTop: 0 }}>
                Present on the subject page but missing from the draft (usually no usable verified claim).
              </p>
              <table>
                <thead>
                  <tr><th>Attribute</th><th>Baseline value</th><th>Reason</th></tr>
                </thead>
                <tbody>
                  {omittedUnverified.map((o) => (
                    <tr key={`${o.attribute}-${o.baseline_value}`}>
                      <td className="mono">{o.attribute}</td>
                      <td>{o.baseline_value}</td>
                      <td><span className="badge flag">{o.reason.replace(/_/g, " ")}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {consolidatedBaseline.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <h3 style={{ marginTop: 0 }}>Consolidated specifications (still present)</h3>
              <p className="muted" style={{ marginTop: 0 }}>
                Duplicate or renamed baseline rows merged into the draft labels below — not omissions.
              </p>
              <table>
                <thead>
                  <tr><th>Attribute</th><th>Baseline value</th><th>Reason</th></tr>
                </thead>
                <tbody>
                  {consolidatedBaseline.map((o) => (
                    <tr key={`c-${o.attribute}-${o.baseline_value}`}>
                      <td className="mono">{o.attribute}</td>
                      <td>{o.baseline_value}</td>
                      <td><span className="badge pass">{o.reason.replace(/_/g, " ")}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {unjustifiedDeletions.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <h3 style={{ marginTop: 0 }}>Unjustified baseline deletions (RET-001)</h3>
              <p className="muted" style={{ marginTop: 0 }}>
                Baseline concepts removed on light/medium without a banned, contradicted, duplicate, or promotional justification.
              </p>
              <table>
                <thead>
                  <tr><th>Section</th><th>Concept</th><th>Baseline excerpt</th></tr>
                </thead>
                <tbody>
                  {unjustifiedDeletions.map((r) => (
                    <tr key={`${r.section}-${r.concept}`}>
                      <td className="mono">{r.section}</td>
                      <td>{r.concept}</td>
                      <td className="muted">{r.baseline_excerpt}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(changeReport.changes || []).length > 0 && (
            <table>
              <thead>
                <tr><th>Section</th><th>Category</th><th>Summary</th></tr>
              </thead>
              <tbody>
                {(changeReport.changes || []).map((c, i) => (
                  <tr key={i}>
                    <td className="mono">{c.section}</td>
                    <td><span className="badge">{c.category}</span></td>
                    <td>
                      {c.summary}
                      {(c.before || c.after) && (
                        <div className="muted" style={{ fontSize: "0.85rem", marginTop: 6 }}>
                          {c.before ? <div><strong>Before:</strong> {c.before}</div> : null}
                          {c.after ? <div><strong>After:</strong> {c.after}</div> : null}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {(changeReport.sections || []).length > 0 && (
            <>
              <h3>Section side-by-side</h3>
              {(changeReport.sections || []).map((s) => (
                <div className="draft-block" key={s.section}>
                  <h3 style={{ textTransform: "capitalize" }}>
                    {s.section}
                    {s.intensity ? <span className="badge" style={{ marginLeft: 8 }}>{s.intensity}</span> : null}
                    {(s.baseline_unavailable || fallbackSections.has(s.section)) && (
                      <span className="badge fail" style={{ marginLeft: 8 }}>
                        baseline unavailable → heavy
                        {s.requested_intensity ? ` (was ${s.requested_intensity})` : ""}
                      </span>
                    )}
                  </h3>
                  <div className="compare-grid">
                    <div className="compare-col">
                      <div className="compare-label">
                        Baseline
                        {(s.baseline_unavailable || fallbackSections.has(s.section)) ? " (not available)" : ""}
                      </div>
                      <div className="compare-body">
                        {normalizeCompareText(s.baseline || "—", s.section) || "—"}
                      </div>
                    </div>
                    <div className="compare-col">
                      <div className="compare-label">Draft</div>
                      <div className="compare-body">
                        {normalizeCompareText(s.draft || "—", s.section) || "—"}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      )}

      {compliance && (
        <div className="panel">
          <h2>Compliance report</h2>
          <p>
            Disposition: <span className={`badge ${compliance.disposition.toLowerCase()}`}>{compliance.disposition}</span>
            {" "}· {compliance.passed} passed / {compliance.failed} failed / {compliance.flagged} flagged
            {" "}of {compliance.rules_evaluated}
          </p>
          <table>
            <thead>
              <tr><th>Rule</th><th>Status</th><th>Evidence</th></tr>
            </thead>
            <tbody>
              {compliance.results.map((r) => (
                <tr key={r.rule_id}>
                  <td>
                    <div className="mono">{r.rule_id}</div>
                    <div className="muted" style={{ fontSize: "0.85rem" }}>{r.description}</div>
                  </td>
                  <td><span className={`badge ${r.status.toLowerCase()}`}>{r.status}{r.auto_fixed ? " · auto" : ""}</span></td>
                  <td>{r.evidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {draft && (
        <div className="panel">
          <h2>Draft {draft.word_count ? `· ${draft.word_count} words` : ""}</h2>
          <h3 style={{ marginTop: 0 }}>{draft.title}</h3>
          <div className="draft-block">
            <h3>Overview</h3>
            {(draft.overview || []).map((b, i) => (
              <div key={i}>
                <p>{b.text}</p>
                <div className="claim-ids">{(b.claim_ids || []).join(", ")}</div>
              </div>
            ))}
          </div>
          <div className="draft-block">
            <h3>Features</h3>
            <div>
              {(draft.features || []).map((f, i) => (
                isPerfectForHeading(f.feature) ? (
                  <div key={i} style={{ margin: "10px 0 6px" }}>
                    <strong>{f.feature.replace(/\s*:\s*$/, "")}:</strong>
                    <div className="claim-ids">{(f.claim_ids || []).join(", ")}</div>
                  </div>
                ) : (
                  <div key={i} style={{ display: "flex", alignItems: "flex-start", gap: 8, marginBottom: 8 }}>
                    <span aria-hidden="true">•</span>
                    <div>
                      <strong>{f.feature}</strong> — {f.benefit}
                      <div className="claim-ids">{(f.claim_ids || []).join(", ")}</div>
                    </div>
                  </div>
                )
              ))}
            </div>
          </div>
          <div className="draft-block">
            <h3>Specifications</h3>
            <table>
              <tbody>
                {(draft.specifications || []).map((s, i) => (
                  <tr key={i}>
                    <td>{s.attribute}</td>
                    <td>{s.value}<div className="claim-ids">{(s.claim_ids || []).join(", ")}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="draft-block">
            <h3>FAQs</h3>
            {(draft.faqs || []).length === 0 ? (
              <p className="muted">No FAQs in this draft (FAQ-001 expects 3–6).</p>
            ) : (
              <ul>
                {(draft.faqs || []).map((q, i) => (
                  <li key={i} style={{ marginBottom: 10 }}>
                    <strong>{q.question}</strong>
                    <div>{q.answer}</div>
                    <div className="claim-ids">{(q.claim_ids || []).join(", ")}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {draft.comparison && (draft.comparison.columns || []).length > 0 ? (
            <div className="draft-block">
              <h3>How it compares</h3>
              <div style={{ overflowX: "auto" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Attribute</th>
                      {(draft.comparison.columns || []).map((col) => (
                        <th key={col}>{col}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(draft.comparison.rows || []).map((row, i) => (
                      <tr key={i}>
                        <td>{row.dimension}</td>
                        {(row.values || []).map((v, j) => (
                          <td key={j}>{v || <span className="muted">—</span>}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {(draft.comparison.choose_if || []).length > 0 && (
                <ul>
                  {(draft.comparison.choose_if || []).map((line, i) => (
                    <li key={i}>
                      <strong>{draft.comparison!.columns[i] || `Column ${i + 1}`}:</strong> {line}
                    </li>
                  ))}
                </ul>
              )}
              <div className="claim-ids">{(draft.comparison.claim_ids || []).join(", ")}</div>
            </div>
          ) : (
            <div className="draft-block">
              <h3>How it compares</h3>
              <p className="muted">
                Omitted — fewer than three suitable alternatives that share overlapping verified specs with the subject (CMP-001).
                Incomplete rows are dropped; sources stay internal (not in PDP copy).
              </p>
            </div>
          )}
        </div>
      )}

      {ledger && (
        <div className="panel">
          <h2>Fact ledger · {ledger.verified_count ?? (ledger.claims || []).filter((c) => c.status === "VERIFIED").length} verified</h2>
          <table>
            <thead><tr><th>ID</th><th>Type</th><th>Status</th><th>Statement</th></tr></thead>
            <tbody>
              {(ledger.claims || []).map((c) => (
                <tr key={c.claim_id}>
                  <td className="mono">{c.claim_id}</td>
                  <td>{c.claim_type}</td>
                  <td><span className={`badge ${c.status === "VERIFIED" ? "pass" : "fail"}`}>{c.status}</span></td>
                  <td>{c.statement}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(ledger.gaps || []).length > 0 && (
            <>
              <h3>Gaps</h3>
              <ul>{ledger.gaps!.map((g) => <li key={g}>{g}</li>)}</ul>
            </>
          )}
        </div>
      )}

      <div className="panel">
        <h2>LLM usage</h2>
        <table>
          <thead><tr><th>Role</th><th>Provider</th><th>Model</th><th>Tokens</th><th>Cost</th></tr></thead>
          <tbody>
            {usage.length === 0 && <tr><td colSpan={5} className="muted">No LLM calls yet.</td></tr>}
            {usage.map((u, i) => (
              <tr key={i}>
                <td>{u.role}</td>
                <td>{u.provider}</td>
                <td className="mono">{u.model}</td>
                <td className="mono">{u.input_tokens} / {u.output_tokens}</td>
                <td className="mono">${u.cost_usd.toFixed(5)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <h2>App FAQs</h2>
        <div className="draft-block">
          <h3>What do rule ID prefixes mean?</h3>
          <table>
            <thead>
              <tr><th>Prefix</th><th>Meaning</th><th>Covers</th></tr>
            </thead>
            <tbody>
              <tr><td className="mono">ACC</td><td>Accuracy</td><td>Product identity, supported claims, evidence excerpts, trusted sources</td></tr>
              <tr><td className="mono">STY</td><td>Style</td><td>UK spelling, banned marketing language, no links / competitor names</td></tr>
              <tr><td className="mono">SEO</td><td>SEO</td><td>Title length, word count, title structure</td></tr>
              <tr><td className="mono">FMT</td><td>Format</td><td>Required output structure (title, overview, features, specs)</td></tr>
              <tr><td className="mono">FAQ</td><td>FAQs</td><td>3–6 research-derived questions with verified answers</td></tr>
              <tr><td className="mono">CMP</td><td>Comparison</td><td>How it compares table — only when enough verified alternatives exist</td></tr>
              <tr><td className="mono">GEO</td><td>Gap / GEO coverage</td><td>Competitive content gaps addressed</td></tr>
              <tr><td className="mono">CLT</td><td>Client</td><td>Client-specific policy (e.g. allowed SGS site benefits)</td></tr>
            </tbody>
          </table>
          <p className="muted" style={{ marginTop: 8 }}>
            Example: <span className="mono">ACC-003</span> is accuracy rule #3. Prefixes are DynEcom conventions for the compliance report.
          </p>
        </div>
        <div className="draft-block">
          <h3>What do PASS / FAIL / FLAG / SKIP mean?</h3>
          <ul>
            <li><strong>PASS</strong> — rule satisfied (sometimes after auto-correct)</li>
            <li><strong>FAIL</strong> — checked rule not met</li>
            <li><strong>FLAG</strong> — preferred rule not fully met; hold for review</li>
            <li><strong>SKIP</strong> — rule not applicable to this run</li>
          </ul>
        </div>
        <div className="draft-block">
          <h3>When is copy released?</h3>
          <p>
            Only when disposition is <span className="badge released">RELEASE</span> (no mandatory failures).
            {" "}<span className="badge hold">HOLD</span> means preferred issues remain (for example GEO-001).
            {" "}<span className="badge reject">REJECT</span> means mandatory rules failed.
          </p>
        </div>
        <div className="draft-block">
          <h3>What are claim IDs under the draft?</h3>
          <p className="muted" style={{ margin: 0 }}>
            Each draft block should cite verified fact-ledger IDs (e.g. <span className="mono">C001</span>).
            That ties copy back to source excerpts checked by <span className="mono">ACC-002</span> / <span className="mono">ACC-003</span>.
          </p>
        </div>
        <div className="draft-block">
          <h3>What do Light / Medium / Heavy rewrite intensity mean?</h3>
          <p style={{ marginTop: 0 }}>
            Intensity applies only to <strong>title</strong>, <strong>overview</strong>, <strong>features</strong>, and{" "}
            <strong>specifications</strong>. FAQs, comparison, and site benefits are always written fully when eligible.
            Accuracy fixes always apply — even on light, false or unsupported claims and banned marketing language are corrected.
          </p>
          <table>
            <thead>
              <tr><th>Level</th><th>Guidance</th></tr>
            </thead>
            <tbody>
              <tr>
                <td className="mono">light</td>
                <td>
                  Edit in place against the customer baseline. Preserve sentence order and phrasing where still true
                  and policy-compliant. Change only unsupported/false claims, banned language, spelling/terminology,
                  and clearly decision-critical missing verified facts. Prefer the smallest wording change; do not
                  move content into a different section.
                </td>
              </tr>
              <tr>
                <td className="mono">medium</td>
                <td>
                  Keep the section&apos;s role and rough skeleton from the baseline. Sentences may be rewritten and
                  reordered for clarity, and verified claims covered, but do not freely re-author from scratch when
                  baseline content is still accurate.
                </td>
              </tr>
              <tr>
                <td className="mono">heavy</td>
                <td>
                  Author the section from the verified claims ledger. Baseline is optional product context only —
                  customer phrasing and structure are not preserved.
                </td>
              </tr>
            </tbody>
          </table>
          <p className="muted" style={{ marginTop: 8 }}>
            If a dialed section has no usable baseline scrape text, intensity is defaulted to{" "}
            <span className="mono">heavy</span> for that section (shown as a rewrite fallback on the run).
          </p>
        </div>
      </div>
    </div>
  );
}

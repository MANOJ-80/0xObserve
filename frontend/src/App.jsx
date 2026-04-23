import { startTransition, useDeferredValue, useEffect, useMemo, useState } from "react";
import {
  createPlaygroundChat,
  createEval,
  fetchCostStats,
  fetchEvals,
  fetchHealth,
  fetchLatencyStats,
  fetchOverview,
  fetchTraceDetail,
  fetchTraces,
  getApiBaseUrl,
} from "./api";

const initialOverview = {
  total_calls: 0,
  total_cost_usd: 0,
  avg_latency_ms: 0,
  active_models: [],
};

const initialTracePage = {
  total: 0,
  limit: 25,
  offset: 0,
  items: [],
};

const initialFilters = {
  q: "",
  model: "",
  session_id: "",
  tag: "",
  has_error: "",
  has_eval: "",
  limit: 25,
  offset: 0,
};

const initialEvalForm = {
  name: "",
  criteria: "",
  judge_model: "gemma4",
};

const initialPlaygroundForm = {
  model: "gemma2:2b",
  prompt: "",
  system_prompt: "",
  temperature: "0.2",
  max_tokens: "",
  session_id: `playground-${Date.now()}`,
};

function formatDate(value) {
  if (!value) {
    return "n/a";
  }
  return new Date(value).toLocaleString();
}

function App() {
  const [health, setHealth] = useState({ status: "loading", services: {} });
  const [overview, setOverview] = useState(initialOverview);
  const [costStats, setCostStats] = useState([]);
  const [latencyStats, setLatencyStats] = useState([]);
  const [tracePage, setTracePage] = useState(initialTracePage);
  const [selectedTraceId, setSelectedTraceId] = useState(null);
  const [selectedTrace, setSelectedTrace] = useState(null);
  const [selectedTraceIds, setSelectedTraceIds] = useState([]);
  const [evals, setEvals] = useState([]);
  const [filters, setFilters] = useState(initialFilters);
  const [evalForm, setEvalForm] = useState(initialEvalForm);
  const [streamState, setStreamState] = useState("connecting");
  const [isLoadingTraces, setIsLoadingTraces] = useState(false);
  const [isSubmittingEval, setIsSubmittingEval] = useState(false);
  const [isSubmittingPlayground, setIsSubmittingPlayground] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [playgroundForm, setPlaygroundForm] = useState(initialPlaygroundForm);
  const [playgroundResult, setPlaygroundResult] = useState(null);

  const deferredSearch = useDeferredValue(filters.q);

  const comparedTraces = useMemo(() => {
    const ids = selectedTraceIds.slice(0, 2);
    return ids
      .map((id) => {
        if (selectedTrace?.trace_id === id) {
          return selectedTrace;
        }
        return tracePage.items.find((item) => item.trace_id === id) || null;
      })
      .filter(Boolean);
  }, [selectedTrace, selectedTraceIds, tracePage.items]);

  async function loadOverview() {
    const [healthData, overviewData, costData, latencyData, evalData] = await Promise.all([
      fetchHealth(),
      fetchOverview(),
      fetchCostStats(),
      fetchLatencyStats(),
      fetchEvals(),
    ]);
    startTransition(() => {
      setHealth(healthData);
      setOverview(overviewData);
      setCostStats(costData);
      setLatencyStats(latencyData);
      setEvals(evalData);
    });
  }

  async function loadTraces(nextSelectedTraceId = selectedTraceId) {
    setIsLoadingTraces(true);
    try {
      const query = {
        ...filters,
        q: deferredSearch,
        has_error: normalizeFilterValue(filters.has_error),
        has_eval: normalizeFilterValue(filters.has_eval),
      };
      const page = await fetchTraces(query);
      startTransition(() => {
        setTracePage(page);
      });
      if (nextSelectedTraceId) {
        const detail = await fetchTraceDetail(nextSelectedTraceId);
        startTransition(() => {
          setSelectedTrace(detail);
        });
      } else {
        startTransition(() => {
          setSelectedTrace(null);
        });
      }
      setErrorMessage("");
    } catch (error) {
      setErrorMessage(error.message);
    } finally {
      setIsLoadingTraces(false);
    }
  }

  async function refreshAll(nextSelectedTraceId = selectedTraceId) {
    await Promise.all([loadOverview(), loadTraces(nextSelectedTraceId)]);
  }

  useEffect(() => {
    refreshAll().catch((error) => setErrorMessage(error.message));
  }, []);

  useEffect(() => {
    loadTraces().catch((error) => setErrorMessage(error.message));
  }, [
    deferredSearch,
    filters.model,
    filters.session_id,
    filters.tag,
    filters.has_error,
    filters.has_eval,
    filters.limit,
    filters.offset,
  ]);

  useEffect(() => {
    if (!selectedTraceId) {
      setSelectedTrace(null);
      return;
    }
    fetchTraceDetail(selectedTraceId)
      .then((detail) => {
        startTransition(() => {
          setSelectedTrace(detail);
        });
      })
      .catch((error) => setErrorMessage(error.message));
  }, [selectedTraceId]);

  useEffect(() => {
    const events = new EventSource(`${getApiBaseUrl()}/stream`);
    events.onopen = () => setStreamState("connected");
    events.onerror = () => setStreamState("disconnected");
    events.onmessage = () => {
      refreshAll().catch(() => undefined);
    };
    return () => events.close();
  }, [selectedTraceId, deferredSearch, filters.model, filters.session_id, filters.tag, filters.has_error, filters.has_eval, filters.limit, filters.offset]);

  async function submitEval(event) {
    event.preventDefault();
    if (selectedTraceIds.length === 0) {
      setErrorMessage("Select at least one trace to create an eval.");
      return;
    }
    setIsSubmittingEval(true);
    try {
      await createEval({
        ...evalForm,
        trace_ids: selectedTraceIds,
      });
      setEvalForm(initialEvalForm);
      await refreshAll(selectedTraceId);
      setErrorMessage("");
    } catch (error) {
      setErrorMessage(error.message);
    } finally {
      setIsSubmittingEval(false);
    }
  }

  async function submitPlayground(event) {
    event.preventDefault();
    if (!playgroundForm.prompt.trim()) {
      setErrorMessage("Enter a prompt before sending to playground.");
      return;
    }

    setIsSubmittingPlayground(true);
    try {
      const result = await createPlaygroundChat({
        model: playgroundForm.model,
        prompt: playgroundForm.prompt,
        system_prompt: playgroundForm.system_prompt || undefined,
        temperature: Number(playgroundForm.temperature || 0.2),
        max_tokens: playgroundForm.max_tokens ? Number(playgroundForm.max_tokens) : undefined,
        session_id: playgroundForm.session_id || undefined,
        tags: ["playground", "ui-live"],
      });
      setPlaygroundResult(result);
      setPlaygroundForm((current) => ({ ...current, prompt: "" }));
      setSelectedTraceId(result.trace_id);
      setSelectedTraceIds((current) => {
        if (current.includes(result.trace_id)) {
          return current;
        }
        if (current.length >= 2) {
          return [...current.slice(1), result.trace_id];
        }
        return [...current, result.trace_id];
      });
      await refreshAll(result.trace_id);
      setErrorMessage("");
    } catch (error) {
      setErrorMessage(error.message);
    } finally {
      setIsSubmittingPlayground(false);
    }
  }

  function updateFilter(name, value) {
    setFilters((current) => ({
      ...current,
      [name]: value,
      offset: name === "limit" ? 0 : current.offset,
    }));
  }

  function toggleTraceSelection(traceId) {
    setSelectedTraceIds((current) => {
      if (current.includes(traceId)) {
        return current.filter((item) => item !== traceId);
      }
      if (current.length >= 2) {
        return [...current.slice(1), traceId];
      }
      return [...current, traceId];
    });
  }

  return (
    <div className="shell">
      <header className="hero">
        <div>
          <p className="eyebrow">Production-ready local-first LLM observability</p>
          <h1>0xObserve</h1>
          <p className="lede">
            Inspect trace traffic, queue evals, compare prompt changes, and watch live runtime
            behavior from one dashboard.
          </p>
        </div>
        <div className="hero__actions">
          <button className="button button--ghost" onClick={() => refreshAll().catch(() => undefined)}>
            Refresh
          </button>
          <div className={`stream-pill stream-pill--${streamState}`}>stream: {streamState}</div>
        </div>
      </header>

      <section className="grid grid--metrics">
        <MetricCard label="Health" value={health.status} accent={health.status === "ok" ? "good" : "warn"} />
        <MetricCard label="Total Calls" value={overview.total_calls} />
        <MetricCard label="Total Cost" value={`$${overview.total_cost_usd.toFixed(4)}`} />
        <MetricCard label="Avg Latency" value={`${overview.avg_latency_ms} ms`} />
      </section>

      <section className="toolbar">
        <div className="toolbar__group toolbar__group--search">
          <label>
            Search
            <input
              value={filters.q}
              onChange={(event) => updateFilter("q", event.target.value)}
              placeholder="prompt, response, session"
            />
          </label>
        </div>
        <div className="toolbar__group">
          <label>
            Model
            <input
              value={filters.model}
              onChange={(event) => updateFilter("model", event.target.value)}
              placeholder="gemma4"
            />
          </label>
          <label>
            Session
            <input
              value={filters.session_id}
              onChange={(event) => updateFilter("session_id", event.target.value)}
              placeholder="session id"
            />
          </label>
          <label>
            Tag
            <input
              value={filters.tag}
              onChange={(event) => updateFilter("tag", event.target.value)}
              placeholder="demo"
            />
          </label>
          <label>
            Error
            <select value={filters.has_error} onChange={(event) => updateFilter("has_error", event.target.value)}>
              <option value="">All</option>
              <option value="true">Only errors</option>
              <option value="false">Only success</option>
            </select>
          </label>
          <label>
            Eval
            <select value={filters.has_eval} onChange={(event) => updateFilter("has_eval", event.target.value)}>
              <option value="">All</option>
              <option value="true">Evaluated</option>
              <option value="false">Not evaluated</option>
            </select>
          </label>
        </div>
      </section>

      <section className="grid grid--secondary">
        <Panel title="Playground Chat" subtitle="Send live prompts to Ollama and auto-log traces.">
          <form className="playground-form" onSubmit={submitPlayground}>
            <div className="playground-controls">
              <label>
                Model
                <input
                  value={playgroundForm.model}
                  onChange={(event) => setPlaygroundForm((current) => ({ ...current, model: event.target.value }))}
                  placeholder="gemma2:2b"
                  required
                />
              </label>
              <label>
                Temperature
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="2"
                  value={playgroundForm.temperature}
                  onChange={(event) => setPlaygroundForm((current) => ({ ...current, temperature: event.target.value }))}
                />
              </label>
              <label>
                Max Tokens
                <input
                  type="number"
                  min="1"
                  value={playgroundForm.max_tokens}
                  onChange={(event) => setPlaygroundForm((current) => ({ ...current, max_tokens: event.target.value }))}
                  placeholder="optional"
                />
              </label>
              <label>
                Session
                <input
                  value={playgroundForm.session_id}
                  onChange={(event) => setPlaygroundForm((current) => ({ ...current, session_id: event.target.value }))}
                  placeholder="playground-session"
                />
              </label>
            </div>
            <label>
              System Prompt (optional)
              <textarea
                rows={3}
                value={playgroundForm.system_prompt}
                onChange={(event) => setPlaygroundForm((current) => ({ ...current, system_prompt: event.target.value }))}
                placeholder="You are a concise assistant for support teams."
              />
            </label>
            <label>
              Prompt
              <textarea
                rows={5}
                value={playgroundForm.prompt}
                onChange={(event) => setPlaygroundForm((current) => ({ ...current, prompt: event.target.value }))}
                placeholder="Ask your live prompt here..."
                required
              />
            </label>
            <div className="form-footer">
              <span>Sends to Ollama via backend and logs a trace automatically.</span>
              <button className="button" disabled={isSubmittingPlayground} type="submit">
                {isSubmittingPlayground ? "Sending..." : "Send Prompt"}
              </button>
            </div>
          </form>
        </Panel>

        <Panel title="Latest Playground Result" subtitle="Most recent response returned from model.">
          {playgroundResult ? (
            <div className="playground-result">
              <div className="trace-detail__meta">
                <MetricInline label="Model" value={playgroundResult.model} />
                <MetricInline label="Session" value={playgroundResult.session_id || "n/a"} />
                <MetricInline label="Latency" value={`${playgroundResult.latency_ms} ms`} />
                <MetricInline
                  label="Tokens"
                  value={`${playgroundResult.token_in ?? 0} in / ${playgroundResult.token_out ?? 0} out`}
                />
              </div>
              <div className="detail-block">
                <h3>Response</h3>
                <pre>{playgroundResult.response}</pre>
              </div>
              <p className="playground-trace-link">Trace ID: {playgroundResult.trace_id}</p>
            </div>
          ) : (
            <EmptyState text="Send a prompt from Playground Chat to see the latest response here." />
          )}
        </Panel>
      </section>

      {errorMessage ? <div className="alert">{errorMessage}</div> : null}

      <section className="grid grid--content">
        <Panel title={`Traces (${tracePage.total})`} subtitle={isLoadingTraces ? "Refreshing..." : "Select up to 2 traces for compare or evals."}>
          <div className="table-wrap">
            <table className="trace-table">
              <thead>
                <tr>
                  <th></th>
                  <th>Model</th>
                  <th>Session</th>
                  <th>Prompt</th>
                  <th>Latency</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {tracePage.items.map((trace) => (
                  <tr
                    key={trace.trace_id}
                    className={selectedTraceId === trace.trace_id ? "row--active" : ""}
                    onClick={() => setSelectedTraceId(trace.trace_id)}
                  >
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedTraceIds.includes(trace.trace_id)}
                        onChange={(event) => {
                          event.stopPropagation();
                          toggleTraceSelection(trace.trace_id);
                        }}
                      />
                    </td>
                    <td>{trace.model}</td>
                    <td>{trace.session_id || "n/a"}</td>
                    <td className="cell-clip">{trace.prompt}</td>
                    <td>{trace.latency_ms ?? 0} ms</td>
                    <td>{formatDate(trace.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {tracePage.items.length === 0 ? <EmptyState text="No traces match the current filters." /> : null}
          </div>
          <div className="pagination">
            <span>
              {tracePage.offset + 1}-{Math.min(tracePage.offset + tracePage.items.length, tracePage.total)} of {tracePage.total}
            </span>
            <div className="pagination__actions">
              <button
                className="button button--ghost"
                disabled={filters.offset === 0}
                onClick={() => updateFilter("offset", Math.max(0, filters.offset - filters.limit))}
              >
                Prev
              </button>
              <button
                className="button button--ghost"
                disabled={filters.offset + filters.limit >= tracePage.total}
                onClick={() => updateFilter("offset", filters.offset + filters.limit)}
              >
                Next
              </button>
            </div>
          </div>
        </Panel>

        <Panel title="Trace Detail" subtitle={selectedTrace ? selectedTrace.trace_id : "Pick a trace from the table."}>
          {selectedTrace ? (
            <div className="trace-detail">
              <div className="trace-detail__meta">
                <MetricInline label="Model" value={selectedTrace.model} />
                <MetricInline label="Session" value={selectedTrace.session_id || "n/a"} />
                <MetricInline label="Latency" value={`${selectedTrace.latency_ms ?? 0} ms`} />
                <MetricInline label="Cost" value={`$${selectedTrace.cost_usd.toFixed(4)}`} />
              </div>
              <div className="detail-block">
                <h3>Prompt</h3>
                <pre>{selectedTrace.prompt}</pre>
              </div>
              <div className="detail-block">
                <h3>Response</h3>
                <pre>{selectedTrace.response || selectedTrace.error || "No output"}</pre>
              </div>
              <div className="detail-block">
                <h3>Eval Results</h3>
                {selectedTrace.eval_results.length === 0 ? (
                  <EmptyState text="This trace has not been evaluated yet." />
                ) : (
                  <div className="eval-result-list">
                    {selectedTrace.eval_results.map((result) => (
                      <article className="eval-result-card" key={`${result.trace_id}-${result.created_at || result.score}`}>
                        <strong>{result.score}</strong>
                        <p>{result.reasoning}</p>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <EmptyState text="Trace detail will appear here after you select a row." />
          )}
        </Panel>
      </section>

      <section className="grid grid--secondary">
        <Panel title="Eval Composer" subtitle="Queued runs execute in the background.">
          <form className="eval-form" onSubmit={submitEval}>
            <label>
              Run Name
              <input
                value={evalForm.name}
                onChange={(event) => setEvalForm((current) => ({ ...current, name: event.target.value }))}
                placeholder="production regression gate"
                required
              />
            </label>
            <label>
              Judge Model
              <input
                value={evalForm.judge_model}
                onChange={(event) => setEvalForm((current) => ({ ...current, judge_model: event.target.value }))}
                placeholder="gemma4"
                required
              />
            </label>
            <label>
              Criteria
              <textarea
                value={evalForm.criteria}
                onChange={(event) => setEvalForm((current) => ({ ...current, criteria: event.target.value }))}
                placeholder="Response should be concise, accurate, and directly answer the request."
                required
                rows={5}
              />
            </label>
            <div className="form-footer">
              <span>{selectedTraceIds.length} trace(s) selected</span>
              <button className="button" disabled={isSubmittingEval} type="submit">
                {isSubmittingEval ? "Queueing..." : "Create Eval"}
              </button>
            </div>
          </form>
        </Panel>

        <Panel title="Queued / Recent Evals" subtitle="Latest background runs.">
          {evals.length === 0 ? (
            <EmptyState text="No eval runs yet." />
          ) : (
            <div className="eval-run-list">
              {evals.map((run) => (
                <article className="eval-run-card" key={run.id}>
                  <div className="eval-run-card__header">
                    <strong>{run.name}</strong>
                    <span className={`status status--${run.status}`}>{run.status}</span>
                  </div>
                  <p>{run.judge_model}</p>
                  <div className="eval-run-card__meta">
                    <span>{run.trace_count} traces</span>
                    <span>{run.result_count} results</span>
                    <span>{run.avg_score ?? "-"}</span>
                  </div>
                  {run.error_message ? <p className="eval-run-card__error">{run.error_message}</p> : null}
                </article>
              ))}
            </div>
          )}
        </Panel>
      </section>

      <section className="grid grid--secondary">
        <Panel title="Trace Compare" subtitle="Compare the selected traces side by side.">
          {comparedTraces.length < 2 ? (
            <EmptyState text="Select 2 traces from the table to compare prompts and responses." />
          ) : (
            <div className="compare-grid">
              {comparedTraces.map((trace) => (
                <article className="compare-card" key={trace.trace_id}>
                  <header>
                    <strong>{trace.model}</strong>
                    <span>{trace.session_id || "n/a"}</span>
                  </header>
                  <div className="detail-block">
                    <h3>Prompt</h3>
                    <pre>{trace.prompt}</pre>
                  </div>
                  <div className="detail-block">
                    <h3>Response</h3>
                    <pre>{trace.response || trace.error || "No output"}</pre>
                  </div>
                </article>
              ))}
            </div>
          )}
        </Panel>

        <Panel title="Analytics Snapshot" subtitle={`Active models: ${overview.active_models.join(", ") || "none"}`}>
          <div className="analytics-split">
            <div>
              <h3>Cost By Model</h3>
              {costStats.length === 0 ? (
                <EmptyState text="No cost data yet." />
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th>Calls</th>
                      <th>Cost</th>
                    </tr>
                  </thead>
                  <tbody>
                    {costStats.map((row) => (
                      <tr key={row.model}>
                        <td>{row.model}</td>
                        <td>{row.calls}</td>
                        <td>${row.total_cost_usd.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
            <div>
              <h3>Latency Percentiles</h3>
              {latencyStats.length === 0 ? (
                <EmptyState text="No latency data yet." />
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th>P50</th>
                      <th>P90</th>
                      <th>P95</th>
                    </tr>
                  </thead>
                  <tbody>
                    {latencyStats.map((row) => (
                      <tr key={row.model}>
                        <td>{row.model}</td>
                        <td>{row.p50} ms</td>
                        <td>{row.p90} ms</td>
                        <td>{row.p95} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </Panel>
      </section>
    </div>
  );
}

function normalizeFilterValue(value) {
  if (value === "") {
    return undefined;
  }
  return value === "true";
}

function MetricCard({ label, value, accent }) {
  return (
    <article className={`metric-card ${accent ? `metric-card--${accent}` : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}

function MetricInline({ label, value }) {
  return (
    <div className="metric-inline">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function Panel({ title, subtitle, children }) {
  return (
    <section className="panel">
      <div className="panel__header">
        <div>
          <h2>{title}</h2>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
      </div>
      {children}
    </section>
  );
}

function EmptyState({ text }) {
  return <p className="empty-state">{text}</p>;
}

export default App;

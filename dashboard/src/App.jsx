import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { dashboardApi } from "./api";
import {
  decisionTone,
  describeStopGap,
  describeTargetGap,
  directionArrow,
  formatIST,
  formatPercent,
  formatPrice,
  formatShortDate,
  outcomeLabel,
  outcomeTone,
  priceProgress,
} from "./utils";

const CHART_COLORS = ["#16a34a", "#dc2626", "#2563eb", "#d97706", "#7c3aed"];

function MetricCard({ label, value, detail, tone = "default", indicator }) {
  return (
    <article className={`metric-card ${tone}`}>
      <div className="metric-header">
        <span>{label}</span>
        {indicator && <span className={`metric-dot ${tone}`} aria-hidden="true" />}
      </div>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </article>
  );
}

function EmptyState({ message }) {
  return <div className="empty-state">{message}</div>;
}

function ChartCard({ title, subtitle, children }) {
  return (
    <article className="chart-card">
      <div className="chart-card-header">
        <h3>{title}</h3>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {children}
    </article>
  );
}

function OutcomeDistribution({ distribution }) {
  const data = Object.entries(distribution || {})
    .filter(([, value]) => value > 0)
    .map(([name, value]) => ({ name: outcomeLabel(name), value }));
  if (!data.length) return <EmptyState message="No evaluation outcomes yet." />;
  return (
    <ResponsiveContainer width="100%" height={250}>
      <PieChart>
        <Pie data={data} dataKey="value" nameKey="name" innerRadius={55}>
          {data.map((_, index) => (
            <Cell key={index} fill={CHART_COLORS[index % CHART_COLORS.length]} />
          ))}
        </Pie>
        <Tooltip />
        <Legend />
      </PieChart>
    </ResponsiveContainer>
  );
}

function TargetStopChart({ metrics }) {
  const data = [
    {
      name: "Target",
      rate: metrics?.target_achievement_rate_percentage ?? 0,
      fill: "#16a34a",
    },
    {
      name: "Stop-loss",
      rate: metrics?.stop_loss_rate_percentage ?? 0,
      fill: "#dc2626",
    },
  ];
  return (
    <ResponsiveContainer width="100%" height={250}>
      <BarChart data={data}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="name" />
        <YAxis unit="%" />
        <Tooltip formatter={(value) => formatPercent(value)} />
        <Bar dataKey="rate" radius={[6, 6, 0, 0]}>
          {data.map((entry, index) => (
            <Cell key={index} fill={entry.fill} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function MonthlyTrend({ data }) {
  if (!data?.length) return <EmptyState message="No monthly trend available." />;
  return (
    <ResponsiveContainer width="100%" height={250}>
      <LineChart data={data}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="month" />
        <YAxis unit="%" />
        <Tooltip formatter={(value) => formatPercent(value)} />
        <Legend />
        <Line
          type="monotone"
          dataKey="directional_accuracy_percentage"
          name="Directional accuracy"
          stroke="#2563eb"
          strokeWidth={2}
        />
        <Line
          type="monotone"
          dataKey="target_achievement_rate_percentage"
          name="Target achievement"
          stroke="#16a34a"
          strokeWidth={2}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

function PerformanceBars({ data, dataKey, nameKey, title }) {
  if (!data?.length) return <EmptyState message={`No ${title.toLowerCase()} data.`} />;
  return (
    <ResponsiveContainer width="100%" height={250}>
      <BarChart data={data}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey={nameKey} />
        <YAxis unit="%" />
        <Tooltip formatter={(value) => formatPercent(value)} />
        <Bar dataKey={dataKey} name={title} fill="#2563eb" radius={[6, 6, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function PredictionDetails({ item, onClose }) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setError("");
    dashboardApi
      .evaluation(item.prediction.prediction_id)
      .then((result) => {
        if (active) setDetail(result);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [item]);

  const evaluation = detail?.evaluation || item.evaluation;
  const prediction = item.prediction;
  const chartData = (evaluation?.market_bars || []).map((bar) => ({
    time: formatIST(bar.timestamp),
    close: bar.close,
  }));

  return (
    <div className="drawer-backdrop" onMouseDown={onClose}>
      <aside className="drawer" onMouseDown={(event) => event.stopPropagation()}>
        <button className="close-button" onClick={onClose} aria-label="Close">
          ✕
        </button>
        <h2>{prediction.trading_symbol} prediction details</h2>
        {error && <div className="error-banner">{error}</div>}
        <div className="detail-grid">
          <span>Prediction date</span>
          <strong>{formatIST(prediction.analysis_timestamp)}</strong>
          <span>Decision</span>
          <strong>{prediction.decision}</strong>
          <span>Predicted direction</span>
          <strong>
            {directionArrow(prediction.expected_direction)}{" "}
            {prediction.expected_direction}
          </strong>
          <span>Reference price</span>
          <strong>{formatPrice(prediction.reference_price)}</strong>
          <span>Entry</span>
          <strong>{formatPrice(prediction.suggested_entry_price)}</strong>
          <span>Target</span>
          <strong>{formatPrice(prediction.target_price)}</strong>
          <span>Stop-loss</span>
          <strong>{formatPrice(prediction.stop_loss)}</strong>
          <span>Outcome</span>
          <strong className={outcomeTone(evaluation?.outcome)}>
            {outcomeLabel(evaluation?.outcome)}
          </strong>
        </div>
        <section>
          <h3>AI reasoning</h3>
          <p>{prediction.reasoning || "No reasoning supplied."}</p>
        </section>
        <section>
          <h3>Price movement</h3>
          {chartData.length ? (
            <ResponsiveContainer width="100%" height={300}>
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" />
                <YAxis />
                <Tooltip formatter={(value) => formatPrice(value)} />
                <Line dataKey="close" stroke="#2563eb" />
                {prediction.suggested_entry_price && (
                  <ReferenceLine
                    y={prediction.suggested_entry_price}
                    stroke="#7c3aed"
                    label="Entry"
                  />
                )}
                {prediction.target_price && (
                  <ReferenceLine
                    y={prediction.target_price}
                    stroke="#16a34a"
                    label="Target"
                  />
                )}
                {prediction.stop_loss && (
                  <ReferenceLine
                    y={prediction.stop_loss}
                    stroke="#dc2626"
                    label="Stop"
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState message="No historical OHLC data is stored for this evaluation." />
          )}
        </section>
        <section>
          <h3>Evaluation explanation</h3>
          <p>{evaluation?.reasoning || "No evaluation is available yet."}</p>
          <p className="muted">
            Data quality: {evaluation?.data_quality || "Unknown"}. Method:{" "}
            {evaluation?.evaluation_method || "Unknown"}.
          </p>
        </section>
        {detail?.timeline?.length > 1 && (
          <section>
            <h3>Evaluation timeline</h3>
            <ol>
              {detail.timeline.map((entry) => (
                <li key={entry.evaluation_id}>
                  {formatIST(entry.evaluation_timestamp)} -{" "}
                  {outcomeLabel(entry.outcome)}
                </li>
              ))}
            </ol>
          </section>
        )}
      </aside>
    </div>
  );
}

function PredictionTable({ items, onOpen, onDelete, deletingId }) {
  const [search, setSearch] = useState("");
  const [outcome, setOutcome] = useState("");
  const [decision, setDecision] = useState("");
  const [horizon, setHorizon] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 10;

  const filtered = useMemo(() => {
    const query = search.toLowerCase();
    return items.filter((item) => {
      const prediction = item.prediction;
      const evaluation = item.evaluation;
      return (
        (!query ||
          prediction.trading_symbol.toLowerCase().includes(query) ||
          prediction.company_name?.toLowerCase().includes(query)) &&
        (!outcome || (evaluation?.outcome || "OPEN") === outcome) &&
        (!decision || prediction.decision === decision) &&
        (!horizon || prediction.prediction_horizon === horizon)
      );
    });
  }, [items, search, outcome, decision, horizon]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);

  useEffect(() => {
    setPage(1);
  }, [search, outcome, decision, horizon]);

  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>Prediction history</h2>
          <p>Click any row to inspect reasoning, price levels, and evaluation timeline.</p>
        </div>
        <div className="filters">
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search stock"
          />
          <select value={outcome} onChange={(event) => setOutcome(event.target.value)}>
            <option value="">All outcomes</option>
            <option value="OPEN">Open</option>
            <option value="TARGET_HIT">Target hit</option>
            <option value="STOP_LOSS_HIT">Stop-loss hit</option>
            <option value="DIRECTION_CORRECT">Direction correct</option>
            <option value="DIRECTION_WRONG">Direction wrong</option>
            <option value="AMBIGUOUS">Ambiguous</option>
          </select>
          <select value={decision} onChange={(event) => setDecision(event.target.value)}>
            <option value="">All decisions</option>
            <option value="BUY">BUY</option>
            <option value="SELL">SELL</option>
            <option value="HOLD">HOLD</option>
            <option value="WAIT">WAIT</option>
          </select>
          <select value={horizon} onChange={(event) => setHorizon(event.target.value)}>
            <option value="">All horizons</option>
            <option value="1 day">1 day</option>
            <option value="1 week">1 week</option>
            <option value="1 month">1 month</option>
          </select>
        </div>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Stock</th>
              <th>Prediction date</th>
              <th>Reference</th>
              <th>Decision</th>
              <th>Direction</th>
              <th>Entry</th>
              <th>Target</th>
              <th>Stop-loss</th>
              <th>Latest</th>
              <th>Outcome</th>
              <th>Success</th>
              <th>Confidence</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((item) => {
              const prediction = item.prediction;
              const evaluation = item.evaluation;
              const outcomeValue = evaluation?.outcome || "OPEN";
              const isDeleting = deletingId === prediction.prediction_id;
              return (
                <tr key={prediction.prediction_id} onClick={() => onOpen(item)}>
                  <td>
                    <strong>{prediction.trading_symbol}</strong>
                    <small>{prediction.company_name || prediction.exchange}</small>
                  </td>
                  <td>{formatIST(prediction.analysis_timestamp)}</td>
                  <td>{formatPrice(prediction.reference_price)}</td>
                  <td>
                    <span className={`pill ${decisionTone(prediction.decision)}`}>
                      {prediction.decision}
                    </span>
                  </td>
                  <td>
                    <span className="direction-chip">
                      {directionArrow(prediction.expected_direction)}{" "}
                      {prediction.expected_direction}
                    </span>
                  </td>
                  <td>{formatPrice(prediction.suggested_entry_price)}</td>
                  <td>{formatPrice(prediction.target_price)}</td>
                  <td>{formatPrice(prediction.stop_loss)}</td>
                  <td>{formatPrice(item.current_price)}</td>
                  <td>
                    <span className={`status ${outcomeTone(outcomeValue)}`}>
                      {outcomeLabel(outcomeValue)}
                    </span>
                  </td>
                  <td>
                    {evaluation?.successful === null ||
                    evaluation?.successful === undefined
                      ? "Pending"
                      : evaluation.successful
                        ? "Yes"
                        : "No"}
                  </td>
                  <td>{formatPercent(prediction.confidence_score)}</td>
                  <td>
                    <button
                      type="button"
                      className="delete-row-btn"
                      disabled={isDeleting}
                      onClick={(event) => {
                        event.stopPropagation();
                        onDelete(prediction);
                      }}
                    >
                      {isDeleting ? "Deleting..." : "Delete"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!visible.length && <EmptyState message="No predictions match these filters." />}
      <div className="pagination">
        <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
          Previous
        </button>
        <span>
          Page {page} of {pageCount}
        </span>
        <button disabled={page >= pageCount} onClick={() => setPage(page + 1)}>
          Next
        </button>
      </div>
    </section>
  );
}

function OpenPredictions({ items, onToggleMonitoring, busyStockIds, onOpen }) {
  const open = useMemo(() => {
    const seen = new Set();
    const latestPerStock = [];
    for (const item of items) {
      if (item.evaluation && item.evaluation.outcome !== "OPEN") continue;
      const key = item.prediction.stock_id || item.prediction.trading_symbol;
      if (seen.has(key)) continue;
      seen.add(key);
      latestPerStock.push(item);
    }
    return latestPerStock;
  }, [items]);
  const activeCount = open.filter((item) => item.monitoring_enabled !== false).length;

  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>Open predictions</h2>
          <p>
            Latest open call per stock. {activeCount} of {open.length} actively
            monitored.
          </p>
        </div>
      </div>
      {!open.length ? (
        <EmptyState message="No open predictions." />
      ) : (
        <div className="open-grid">
          {open.map((item) => {
            const prediction = item.prediction;
            const isMonitoring = item.monitoring_enabled !== false;
            const isBusy = Boolean(busyStockIds[prediction.stock_id]);
            const targetGap = describeTargetGap(
              item.current_price,
              prediction.target_price,
              prediction.expected_direction,
              item.distance_to_target_percentage,
            );
            const stopGap = describeStopGap(
              item.current_price,
              prediction.stop_loss,
              prediction.expected_direction,
              item.distance_to_stop_loss_percentage,
            );
            const progress = priceProgress(
              item.current_price,
              prediction.stop_loss,
              prediction.target_price,
              prediction.expected_direction,
            );

            return (
              <article
                key={prediction.prediction_id}
                className={`open-card ${isMonitoring ? "monitoring" : "paused"}`}
              >
                <div className="open-card-top">
                  <div
                    className="open-card-title"
                    onClick={() => onOpen(item)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        onOpen(item);
                      }
                    }}
                  >
                    <strong>{prediction.trading_symbol}</strong>
                    <div className="badge-row">
                      <span className={`pill ${decisionTone(prediction.decision)}`}>
                        {prediction.decision}
                      </span>
                      <span className="pill neutral">
                        {directionArrow(prediction.expected_direction)}{" "}
                        {prediction.expected_direction}
                      </span>
                      {prediction.prediction_horizon && (
                        <span className="pill subtle">
                          {prediction.prediction_horizon}
                        </span>
                      )}
                    </div>
                  </div>
                  <span
                    className={`monitor-pill ${isMonitoring ? "active" : "paused"}`}
                  >
                    <span className="monitor-dot" aria-hidden="true" />
                    {isMonitoring ? "Monitoring" : "Paused"}
                  </span>
                </div>

                <div className="price-hero">
                  <span className="price-label">Current price</span>
                  <strong className="price-value">
                    {formatPrice(item.current_price)}
                  </strong>
                </div>

                {progress !== null && (
                  <div className="range-block" aria-label="Price position between stop-loss and target">
                    <div className="range-labels">
                      <span>Stop</span>
                      <span>Target</span>
                    </div>
                    <div className="range-track">
                      <div
                        className="range-fill"
                        style={{ width: `${progress}%` }}
                      />
                      <div
                        className="range-marker"
                        style={{ left: `${progress}%` }}
                      />
                    </div>
                  </div>
                )}

                <div className="level-list">
                  <div className="level-row">
                    <div>
                      <span className="level-label">Target</span>
                      <strong className="level-price">
                        {formatPrice(prediction.target_price)}
                      </strong>
                    </div>
                    <span className={`level-gap ${targetGap.tone}`}>
                      {targetGap.text}
                    </span>
                  </div>

                  <div className="level-row">
                    <div>
                      <span className="level-label">Stop-loss</span>
                      <strong className="level-price">
                        {formatPrice(prediction.stop_loss)}
                      </strong>
                    </div>
                    <span className={`level-gap ${stopGap.tone}`}>
                      {stopGap.text}
                    </span>
                  </div>
                </div>

                <div className="open-card-footer">
                  <span className="started-text">
                    Since {formatShortDate(prediction.analysis_timestamp)}
                  </span>
                  <button
                    type="button"
                    className={`toggle-monitor-btn ${isMonitoring ? "pause" : "resume"}`}
                    disabled={isBusy}
                    onClick={() =>
                      onToggleMonitoring(prediction.stock_id, !isMonitoring)
                    }
                  >
                    {isBusy
                      ? "Saving..."
                      : isMonitoring
                        ? "Pause monitoring"
                        : "Resume monitoring"}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");
  const [updatingPrices, setUpdatingPrices] = useState(false);
  const [deletingId, setDeletingId] = useState("");
  const [summary, setSummary] = useState(null);
  const [accuracy, setAccuracy] = useState(null);
  const [stockPerformance, setStockPerformance] = useState([]);
  const [horizonPerformance, setHorizonPerformance] = useState([]);
  const [recent, setRecent] = useState([]);
  const [selected, setSelected] = useState(null);
  const [busyStockIds, setBusyStockIds] = useState({});

  async function load({ silent = false } = {}) {
    if (!silent) setLoading(true);
    setError("");
    try {
      const [summaryResult, accuracyResult, stockResult, horizonResult, recentResult] =
        await Promise.all([
          dashboardApi.summary(),
          dashboardApi.accuracy(),
          dashboardApi.stockPerformance(),
          dashboardApi.horizonPerformance(),
          dashboardApi.recentPredictions(),
        ]);
      setSummary(summaryResult.summary);
      setAccuracy(accuracyResult.accuracy);
      setStockPerformance(stockResult.stock_performance);
      setHorizonPerformance(horizonResult.horizon_performance);
      setRecent(recentResult.recent_predictions);
    } catch (err) {
      setError(err.message);
    } finally {
      if (!silent) setLoading(false);
    }
  }

  async function handleUpdatePrices() {
    setActionError("");
    setActionNotice("");
    setUpdatingPrices(true);
    try {
      const result = await dashboardApi.refreshPrices();
      await load({ silent: true });
      setActionNotice(
        `Updated ${result.updated} stock ${result.updated === 1 ? "price" : "prices"} from Kite MCP.`,
      );
    } catch (err) {
      setActionError(err.message || "Could not update prices from Kite MCP.");
    } finally {
      setUpdatingPrices(false);
    }
  }

  async function handleDeletePrediction(prediction) {
    const confirmed = window.confirm(
      `Delete ${prediction.trading_symbol} prediction from ${formatIST(prediction.analysis_timestamp)}?`,
    );
    if (!confirmed) return;
    setActionError("");
    setActionNotice("");
    setDeletingId(prediction.prediction_id);
    try {
      await dashboardApi.deletePrediction(prediction.prediction_id);
      if (selected?.prediction?.prediction_id === prediction.prediction_id) {
        setSelected(null);
      }
      await load({ silent: true });
      setActionNotice(`Deleted ${prediction.trading_symbol} prediction.`);
    } catch (err) {
      setActionError(err.message || "Could not delete prediction.");
    } finally {
      setDeletingId("");
    }
  }

  async function handleToggleMonitoring(stockId, enabled) {
    setActionError("");
    setBusyStockIds((prev) => ({ ...prev, [stockId]: true }));
    try {
      await dashboardApi.setStockMonitoring(stockId, enabled);
      setRecent((prev) =>
        prev.map((item) =>
          item.prediction.stock_id === stockId
            ? { ...item, monitoring_enabled: enabled }
            : item,
        ),
      );
    } catch (err) {
      setActionError(err.message || "Could not update stock monitoring.");
    } finally {
      setBusyStockIds((prev) => ({ ...prev, [stockId]: false }));
    }
  }

  useEffect(() => {
    load();
  }, []);

  if (loading) return <div className="app-loading">Loading verified data...</div>;
  if (error) {
    return (
      <div className="app-error">
        <h1>Dashboard unavailable</h1>
        <p>{error}</p>
        <button onClick={load}>Retry</button>
      </div>
    );
  }

  return (
    <main>
      <header className="topbar">
        <div>
          <span className="eyebrow">Stock Agent analytics</span>
          <h1>Prediction performance</h1>
          <p>
            Live Firestore evaluation records with clear price indicators. No direct
            trading.
          </p>
        </div>
        <div className="topbar-actions">
          <span className="live-badge">
            <span className="monitor-dot" aria-hidden="true" />
            Live monitoring
          </span>
          <button
            type="button"
            className="update-prices-btn"
            disabled={updatingPrices}
            onClick={handleUpdatePrices}
          >
            {updatingPrices ? "Updating prices..." : "Update latest prices"}
          </button>
          <button type="button" onClick={() => load()}>
            Refresh
          </button>
        </div>
      </header>

      {actionError && <div className="error-banner">{actionError}</div>}
      {actionNotice && <div className="success-banner">{actionNotice}</div>}

      <section className="metric-grid">
        <MetricCard
          label="Total predictions"
          value={summary?.total_predictions ?? 0}
          detail="All tracked calls"
          indicator
        />
        <MetricCard
          label="Successful targets"
          value={summary?.successful_targets ?? 0}
          detail={`${formatPercent(summary?.target_achievement_rate_percentage)} target rate`}
          tone="success"
          indicator
        />
        <MetricCard
          label="Stop-loss hit"
          value={summary?.stop_loss_hits ?? 0}
          detail={`${formatPercent(summary?.stop_loss_rate_percentage)} stop-loss rate`}
          tone="danger"
          indicator
        />
        <MetricCard
          label="Directional accuracy"
          value={formatPercent(summary?.directional_accuracy_percentage)}
          detail="Right direction called"
          tone="primary"
          indicator
        />
        <MetricCard
          label="Open predictions"
          value={summary?.open_predictions ?? 0}
          detail="Actively tracked"
          indicator
        />
        <MetricCard
          label="Overall evaluated"
          value={summary?.overall_evaluated_predictions ?? 0}
          detail="Closed outcomes"
          indicator
        />
      </section>

      <OpenPredictions
        items={recent}
        onToggleMonitoring={handleToggleMonitoring}
        busyStockIds={busyStockIds}
        onOpen={setSelected}
      />

      <section className="chart-grid">
        <ChartCard
          title="Outcome distribution"
          subtitle="Breakdown of all evaluated predictions"
        >
          <OutcomeDistribution distribution={summary?.outcome_distribution} />
        </ChartCard>
        <ChartCard
          title="Target achievement vs stop-loss"
          subtitle="Green targets hit vs red stop-losses hit"
        >
          <TargetStopChart metrics={summary} />
        </ChartCard>
        <ChartCard
          title="Directional accuracy over time"
          subtitle="Monthly trend of direction and target accuracy"
        >
          <MonthlyTrend data={accuracy?.monthly_trend} />
        </ChartCard>
        <ChartCard
          title="Stock-wise directional accuracy"
          subtitle="Accuracy grouped by stock symbol"
        >
          <PerformanceBars
            data={stockPerformance}
            dataKey="directional_accuracy_percentage"
            nameKey="stock_symbol"
            title="Stock accuracy"
          />
        </ChartCard>
        <ChartCard
          title="Prediction horizon performance"
          subtitle="Accuracy across 1 day, 1 week, and 1 month calls"
        >
          <PerformanceBars
            data={horizonPerformance}
            dataKey="directional_accuracy_percentage"
            nameKey="prediction_horizon"
            title="Horizon accuracy"
          />
        </ChartCard>
        <ChartCard
          title="Confidence vs actual success"
          subtitle="How well model confidence aligns with results"
        >
          <PerformanceBars
            data={accuracy?.confidence_bands}
            dataKey="directional_accuracy_percentage"
            nameKey="confidence_range"
            title="Confidence accuracy"
          />
        </ChartCard>
      </section>

      <PredictionTable
        items={recent}
        onOpen={setSelected}
        onDelete={handleDeletePrediction}
        deletingId={deletingId}
      />

      {selected && (
        <PredictionDetails item={selected} onClose={() => setSelected(null)} />
      )}
    </main>
  );
}

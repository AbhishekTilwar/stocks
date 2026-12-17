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
  formatIST,
  formatPercent,
  formatPrice,
  outcomeLabel,
  outcomeTone,
} from "./utils";

const CHART_COLORS = ["#16a34a", "#dc2626", "#2563eb", "#d97706", "#7c3aed"];

function MetricCard({ label, value, detail, tone = "default" }) {
  return (
    <article className={`metric-card ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </article>
  );
}

function EmptyState({ message }) {
  return <div className="empty-state">{message}</div>;
}

function ChartCard({ title, children }) {
  return (
    <article className="chart-card">
      <h3>{title}</h3>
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
    },
    {
      name: "Stop-loss",
      rate: metrics?.stop_loss_rate_percentage ?? 0,
    },
  ];
  return (
    <ResponsiveContainer width="100%" height={250}>
      <BarChart data={data}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="name" />
        <YAxis unit="%" />
        <Tooltip formatter={(value) => formatPercent(value)} />
        <Bar dataKey="rate" fill="#2563eb" />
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
        />
        <Line
          type="monotone"
          dataKey="target_achievement_rate_percentage"
          name="Target achievement"
          stroke="#16a34a"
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
        <Bar dataKey={dataKey} name={title} fill="#2563eb" />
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
          x
        </button>
        <h2>
          {prediction.trading_symbol} prediction details
        </h2>
        {error && <div className="error-banner">{error}</div>}
        <div className="detail-grid">
          <span>Prediction date</span>
          <strong>{formatIST(prediction.analysis_timestamp)}</strong>
          <span>Decision</span>
          <strong>{prediction.decision}</strong>
          <span>Predicted direction</span>
          <strong>{prediction.expected_direction}</strong>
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
            Data quality: {evaluation?.data_quality || "Unknown"}.
            {" "}
            Method: {evaluation?.evaluation_method || "Unknown"}.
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

function PredictionTable({ items, onOpen }) {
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
          <p>Verified backend evaluation records.</p>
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
            </tr>
          </thead>
          <tbody>
            {visible.map((item) => {
              const prediction = item.prediction;
              const evaluation = item.evaluation;
              const outcomeValue = evaluation?.outcome || "OPEN";
              return (
                <tr key={prediction.prediction_id} onClick={() => onOpen(item)}>
                  <td>
                    <strong>{prediction.trading_symbol}</strong>
                    <small>{prediction.company_name || prediction.exchange}</small>
                  </td>
                  <td>{formatIST(prediction.analysis_timestamp)}</td>
                  <td>{formatPrice(prediction.reference_price)}</td>
                  <td>{prediction.decision}</td>
                  <td>{prediction.expected_direction}</td>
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

function OpenPredictions({ items }) {
  const open = items.filter(
    (item) => !item.evaluation || item.evaluation.outcome === "OPEN",
  );
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>Open predictions</h2>
          <p>Still monitored; not labeled successful or unsuccessful.</p>
        </div>
      </div>
      {!open.length ? (
        <EmptyState message="No open predictions." />
      ) : (
        <div className="open-grid">
          {open.map((item) => {
            const prediction = item.prediction;
            return (
              <article key={prediction.prediction_id} className="open-card">
                <strong>{prediction.trading_symbol}</strong>
                <span>{prediction.decision} / {prediction.expected_direction}</span>
                <dl>
                  <dt>Current</dt>
                  <dd>{formatPrice(item.current_price)}</dd>
                  <dt>Target distance</dt>
                  <dd>{formatPercent(item.distance_to_target_percentage)}</dd>
                  <dt>Stop distance</dt>
                  <dd>{formatPercent(item.distance_to_stop_loss_percentage)}</dd>
                  <dt>Age</dt>
                  <dd>{item.prediction_age_days} days</dd>
                  <dt>Remaining</dt>
                  <dd>{item.remaining_horizon_days} days</dd>
                </dl>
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
  const [summary, setSummary] = useState(null);
  const [accuracy, setAccuracy] = useState(null);
  const [stockPerformance, setStockPerformance] = useState([]);
  const [horizonPerformance, setHorizonPerformance] = useState([]);
  const [recent, setRecent] = useState([]);
  const [selected, setSelected] = useState(null);

  async function load() {
    setLoading(true);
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
      setLoading(false);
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
          <p>Verified Firestore evaluation records. No direct trading.</p>
        </div>
        <button onClick={load}>Refresh</button>
      </header>

      <section className="metric-grid">
        <MetricCard label="Total predictions" value={summary?.total_predictions ?? 0} />
        <MetricCard
          label="Successful targets"
          value={summary?.successful_targets ?? 0}
          detail={`${formatPercent(summary?.target_achievement_rate_percentage)} target rate`}
          tone="success"
        />
        <MetricCard
          label="Stop-loss hit"
          value={summary?.stop_loss_hits ?? 0}
          detail={`${formatPercent(summary?.stop_loss_rate_percentage)} stop-loss rate`}
          tone="danger"
        />
        <MetricCard
          label="Directional accuracy"
          value={formatPercent(summary?.directional_accuracy_percentage)}
          detail="Separate from target achievement"
          tone="primary"
        />
        <MetricCard label="Open predictions" value={summary?.open_predictions ?? 0} />
        <MetricCard
          label="Overall evaluated"
          value={summary?.overall_evaluated_predictions ?? 0}
          detail="Excludes open and ambiguous"
        />
      </section>

      <section className="chart-grid">
        <ChartCard title="Outcome distribution">
          <OutcomeDistribution distribution={summary?.outcome_distribution} />
        </ChartCard>
        <ChartCard title="Target achievement vs stop-loss">
          <TargetStopChart metrics={summary} />
        </ChartCard>
        <ChartCard title="Directional accuracy over time">
          <MonthlyTrend data={accuracy?.monthly_trend} />
        </ChartCard>
        <ChartCard title="Stock-wise directional accuracy">
          <PerformanceBars
            data={stockPerformance}
            dataKey="directional_accuracy_percentage"
            nameKey="stock_symbol"
            title="Stock accuracy"
          />
        </ChartCard>
        <ChartCard title="Prediction horizon performance">
          <PerformanceBars
            data={horizonPerformance}
            dataKey="directional_accuracy_percentage"
            nameKey="prediction_horizon"
            title="Horizon accuracy"
          />
        </ChartCard>
        <ChartCard title="Confidence vs actual success">
          <PerformanceBars
            data={accuracy?.confidence_bands}
            dataKey="directional_accuracy_percentage"
            nameKey="confidence_range"
            title="Confidence accuracy"
          />
        </ChartCard>
      </section>

      <OpenPredictions items={recent} />
      <PredictionTable items={recent} onOpen={setSelected} />

      {selected && (
        <PredictionDetails item={selected} onClose={() => setSelected(null)} />
      )}
    </main>
  );
}

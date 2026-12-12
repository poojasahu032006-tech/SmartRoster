import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Alert, Badge, EmptyState, KpiCard, LoadingState } from "../components/ui";
import { formatDateTime, formatMonth, humanize, statusTone } from "../utils/format";

function Bars({ items, tone = "" }) {
  const max = Math.max(...items.map((item) => item.value), 1);
  return (
    <div className="sr-bars">
      {items.map((item) => (
        <div className="sr-bar-row" key={item.label}>
          <span>{item.label}</span>
          <div className={`sr-bar-track ${tone}`}>
            <span style={{ width: `${(item.value / max) * 100}%` }} />
          </div>
          <strong>{item.value}</strong>
        </div>
      ))}
    </div>
  );
}

function Donut({ parts }) {
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  return (
    <div className="sr-donut-wrap">
      <svg className="sr-donut" viewBox="0 0 120 120" role="img" aria-label="Brand resource mix">
        <circle cx="60" cy="60" r={radius} fill="none" stroke="#e7edf3" strokeWidth="14" />
        {total > 0 &&
          parts.map((part) => {
            const length = (part.value / total) * circumference;
            const node = (
              <circle
                key={part.label}
                cx="60"
                cy="60"
                r={radius}
                fill="none"
                stroke={part.color}
                strokeWidth="14"
                strokeDasharray={`${length} ${circumference - length}`}
                strokeDashoffset={-offset}
                transform="rotate(-90 60 60)"
              />
            );
            offset += length;
            return node;
          })}
        <text x="60" y="64" textAnchor="middle">
          {total}
        </text>
      </svg>
      <div className="sr-legend">
        {parts.map((part) => (
          <div key={part.label}>
            <i style={{ background: part.color }} />
            {part.label}
            <strong> {part.value}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const [summary, setSummary] = useState(null);
  const [rosters, setRosters] = useState([]);
  const [pods, setPods] = useState([]);
  const [conflicts, setConflicts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const [summaryRes, rosterRes, podRes] = await Promise.all([
          api.dashboard(),
          api.rosters.list(),
          api.pods.list(),
        ]);
        if (!active) return;
        const latest = summaryRes.data.latest_roster;
        let conflictRows = [];
        if (latest?.id) {
          const conflictRes = await api.rosters.conflicts(latest.id, { resolved: false });
          conflictRows = conflictRes.data || [];
        }
        if (!active) return;
        setSummary(summaryRes.data);
        setRosters(rosterRes.data || []);
        setPods(podRes.data || []);
        setConflicts(conflictRows);
      } catch (err) {
        if (active) setError(err.message || "Unable to load the dashboard.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  const conflictBars = useMemo(() => {
    const counts = new Map();
    conflicts.forEach((item) => {
      counts.set(item.conflict_type, (counts.get(item.conflict_type) || 0) + 1);
    });
    return [...counts.entries()]
      .map(([label, value]) => ({ label: humanize(label), value }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 6);
  }, [conflicts]);

  if (loading) return <LoadingState label="Loading operations dashboard…" />;
  if (error) return <Alert tone="danger">{error}</Alert>;
  if (!summary) return <EmptyState title="No dashboard data" />;

  const roster = summary.latest_roster;
  const mandatory = roster?.mandatory_conflicts ?? 0;
  const warnings = roster?.preference_warnings ?? 0;

  return (
    <>
      <div className="sr-kpi-grid">
        <KpiCard label="Active employees" value={summary.active_employees} detail="Currently active workforce" />
        <KpiCard label="Active pods" value={pods.length} detail="Operational teams" />
        <KpiCard
          label="Active brands"
          value={summary.active_brands}
          detail={`${summary.single_resource_brands} single · ${summary.multi_resource_brands} multi`}
        />
        <KpiCard label="Active processes" value={summary.active_processes} detail="Processes in the operating model" />
        <KpiCard
          label="Latest roster"
          value={roster ? roster.status : "None"}
          detail={roster ? `${formatMonth(roster.month)} · v${roster.version}` : "No roster generated"}
          tone={roster?.status === "PUBLISHED" || roster?.status === "VALID" ? "success" : ""}
        />
        <KpiCard
          label="Mandatory conflicts"
          value={roster ? mandatory : "—"}
          detail="Unresolved conflicts block publishing"
          tone={mandatory > 0 ? "danger" : "success"}
        />
        <KpiCard
          label="Preference warnings"
          value={roster ? warnings : "—"}
          detail="Soft alerts on the latest roster"
          tone={warnings > 0 ? "warning" : ""}
        />
        <KpiCard
          label="Single-resource brands"
          value={summary.single_resource_brands}
          detail={`${summary.multi_resource_brands} multi-resource brands`}
        />
      </div>

      {roster && mandatory > 0 && (
        <Alert tone="warning">
          {formatMonth(roster.month)} version {roster.version} still has {mandatory} unresolved mandatory
          conflict{mandatory === 1 ? "" : "s"}. Publishing stays blocked until those conflicts are cleared.
        </Alert>
      )}

      <div className="sr-grid-3">
        <section className="sr-card">
          <div className="sr-card-head">
            <div>
              <h2>Latest roster</h2>
              <p>Status comes from the most recently generated roster.</p>
            </div>
            {roster && <Badge tone={statusTone(roster.status)}>{humanize(roster.status)}</Badge>}
          </div>
          <div className="sr-card-body">
            {roster ? (
              <div className="sr-stack">
                <dl className="sr-definition">
                  <dt>Month</dt>
                  <dd>{formatMonth(roster.month)}</dd>
                  <dt>Version</dt>
                  <dd>{roster.version}</dd>
                  <dt>Generated</dt>
                  <dd>{formatDateTime(roster.generated_at)}</dd>
                  <dt>Mandatory</dt>
                  <dd>{roster.mandatory_conflicts}</dd>
                  <dt>Warnings</dt>
                  <dd>{roster.preference_warnings}</dd>
                </dl>
                <div className="sr-actions">
                  <Link className="sr-btn sr-btn-primary" to={`/roster?id=${roster.id}`}>
                    Open roster
                  </Link>
                  <Link className="sr-btn" to={`/conflicts?id=${roster.id}`}>
                    Review conflicts
                  </Link>
                </div>
              </div>
            ) : (
              <EmptyState
                title="No roster yet"
                detail="Generate a month from Roster Management. Existing records are left unchanged until you do."
                action={
                  <Link className="sr-btn sr-btn-primary" to="/roster">
                    Go to roster workspace
                  </Link>
                }
              />
            )}
          </div>
        </section>

        <section className="sr-card">
          <div className="sr-card-head">
            <div>
              <h2>Brand model</h2>
              <p>Active brands by resource model.</p>
            </div>
          </div>
          <div className="sr-card-body">
            <Donut
              parts={[
                { label: "Single resource", value: summary.single_resource_brands, color: "#1f4b7a" },
                { label: "Multi resource", value: summary.multi_resource_brands, color: "#7ea0c4" },
              ]}
            />
          </div>
        </section>

        <section className="sr-card">
          <div className="sr-card-head">
            <div>
              <h2>Open conflicts</h2>
              <p>Unresolved items on the latest roster.</p>
            </div>
          </div>
          <div className="sr-card-body">
            {conflictBars.length ? (
              <Bars items={conflictBars} tone="is-danger" />
            ) : (
              <EmptyState title="No open conflicts" detail="The latest roster has no unresolved conflicts." />
            )}
          </div>
        </section>
      </div>

      <div className="sr-grid-2">
        <section className="sr-card">
          <div className="sr-card-head">
            <div>
              <h2>Roster activity</h2>
              <p>Generated versions, newest first.</p>
            </div>
          </div>
          <div className="sr-table-wrap">
            <table className="sr-table">
              <thead>
                <tr>
                  <th>Month</th>
                  <th>Version</th>
                  <th>Status</th>
                  <th>Mandatory</th>
                  <th>Warnings</th>
                  <th>Generated</th>
                </tr>
              </thead>
              <tbody>
                {rosters.slice(0, 8).map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link to={`/roster?id=${item.id}`}>{formatMonth(item.roster_month)}</Link>
                    </td>
                    <td>v{item.version}</td>
                    <td>
                      <Badge tone={statusTone(item.status)}>{humanize(item.status)}</Badge>
                    </td>
                    <td>{item.hard_conflict_count}</td>
                    <td>{item.soft_warning_count}</td>
                    <td>{formatDateTime(item.generated_at)}</td>
                  </tr>
                ))}
                {!rosters.length && (
                  <tr>
                    <td colSpan={6}>No rosters have been generated.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="sr-card">
          <div className="sr-card-head">
            <h2>Pods</h2>
          </div>
          <div className="sr-card-body">
            {pods.length ? (
              <Bars
                items={pods.map((pod) => ({
                  label: pod.name,
                  value: pod.employee_count,
                }))}
              />
            ) : (
              <EmptyState title="No pods" />
            )}
            <div className="sr-link-list" style={{ marginTop: 8 }}>
              <Link to="/employees">
                Employee directory <small>Search, edit, and assign pods</small>
              </Link>
              <Link to="/brands">
                Brands and processes <small>Rules, shifts, and assignments</small>
              </Link>
              <Link to="/calendar">
                Calendar <small>Holidays and time off</small>
              </Link>
            </div>
          </div>
        </section>
      </div>
    </>
  );
}

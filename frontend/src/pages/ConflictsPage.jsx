import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { CONFLICT_TYPES } from "../constants";
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  Field,
  LoadingState,
  PageIntro,
  SelectInput,
} from "../components/ui";
import { formatDate, humanize } from "../utils/format";

function suggestionLabel(suggestion) {
  if (typeof suggestion === "string") return suggestion;
  if (!suggestion || typeof suggestion !== "object") return "Apply suggestion";
  return (
    suggestion.label ||
    suggestion.description ||
    suggestion.message ||
    suggestion.action ||
    JSON.stringify(suggestion)
  );
}

export default function ConflictsPage({ user }) {
  const canManage = ["ADMIN", "MANAGER"].includes(user?.role);

  const [rosters, setRosters] = useState([]);
  const [selectedRoster, setSelectedRoster] = useState("");
  const [conflicts, setConflicts] = useState([]);
  const [severity, setSeverity] = useState("ALL");
  const [type, setType] = useState("ALL");
  const [resolution, setResolution] = useState("UNRESOLVED");
  const [loading, setLoading] = useState(true);
  const [resolvingId, setResolvingId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadRosters = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await api.rosters.list();
      const items = response.data || [];
      setRosters(items);
      setSelectedRoster((current) => {
        if (current && items.some((item) => String(item.id) === String(current))) {
          return current;
        }
        return items.length ? String(items[0].id) : "";
      });
    } catch (err) {
      setError(err.message || "Unable to load rosters.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadConflicts = useCallback(async () => {
    if (!selectedRoster) {
      setConflicts([]);
      return;
    }

    setLoading(true);
    setError("");
    try {
      const params = {};
      if (severity !== "ALL") params.severity = severity;
      if (type !== "ALL") params.type = type;
      if (resolution !== "ALL") params.resolved = resolution === "RESOLVED";

      const response = await api.rosters.conflicts(selectedRoster, params);
      setConflicts(response.data || []);
    } catch (err) {
      setError(err.message || "Unable to load conflicts.");
    } finally {
      setLoading(false);
    }
  }, [selectedRoster, severity, type, resolution]);

  useEffect(() => {
    loadRosters();
  }, [loadRosters]);

  useEffect(() => {
    if (selectedRoster) loadConflicts();
  }, [selectedRoster, loadConflicts]);

  async function resolveConflict(conflict, suggestionIndex) {
    if (!canManage) return;

    const label = suggestionLabel(
      (conflict.suggested_resolutions || [])[suggestionIndex]
    );

    if (!window.confirm(`Apply this resolution?\n\n${label}`)) return;

    setResolvingId(conflict.id);
    setError("");
    setSuccess("");

    try {
      await api.rosters.resolve(selectedRoster, conflict.id, {
        suggestion_index: suggestionIndex,
      });
      setSuccess("Resolution submitted. Conflict list refreshed.");
      await loadConflicts();
    } catch (err) {
      setError(err.message || "Unable to resolve this conflict.");
    } finally {
      setResolvingId(null);
    }
  }

  const mandatoryCount = conflicts.filter(
    (item) => item.severity === "MANDATORY"
  ).length;
  const warningCount = conflicts.filter(
    (item) => item.severity === "PREFERENCE"
  ).length;
  const unresolvedCount = conflicts.filter((item) => !item.is_resolved).length;

  if (loading && !rosters.length) {
    return <LoadingState label="Loading roster conflicts..." />;
  }

  return (
    <>
      <PageIntro
        title="Conflict Management"
        detail="Review scheduling gaps, staffing issues and preference warnings. Apply suggested resolutions where available."
        actions={
          <Button onClick={loadConflicts} disabled={!selectedRoster || loading}>
            Refresh
          </Button>
        }
      />

      {error && <Alert tone="danger">{error}</Alert>}
      {success && (
        <Alert tone="success" onClose={() => setSuccess("")}>
          {success}
        </Alert>
      )}

      <section className="sr-card">
        <div className="sr-card-body">
          <div className="sr-form-grid">
            <Field label="Select roster">
              <SelectInput
                value={selectedRoster}
                onChange={(event) => setSelectedRoster(event.target.value)}
              >
                <option value="">Select roster</option>
                {rosters.map((roster) => (
                  <option key={roster.id} value={roster.id}>
                    {roster.roster_month} · Version {roster.version} · {humanize(roster.status)}
                  </option>
                ))}
              </SelectInput>
            </Field>

            <Field label="Severity">
              <SelectInput
                value={severity}
                onChange={(event) => setSeverity(event.target.value)}
              >
                <option value="ALL">All severities</option>
                <option value="MANDATORY">Mandatory</option>
                <option value="PREFERENCE">Preference warning</option>
              </SelectInput>
            </Field>

            <Field label="Conflict type">
              <SelectInput
                value={type}
                onChange={(event) => setType(event.target.value)}
              >
                <option value="ALL">All conflict types</option>
                {CONFLICT_TYPES.map((item) => (
                  <option key={item} value={item}>{humanize(item)}</option>
                ))}
              </SelectInput>
            </Field>

            <Field label="Resolution status">
              <SelectInput
                value={resolution}
                onChange={(event) => setResolution(event.target.value)}
              >
                <option value="UNRESOLVED">Unresolved only</option>
                <option value="RESOLVED">Resolved only</option>
                <option value="ALL">All conflicts</option>
              </SelectInput>
            </Field>
          </div>
        </div>
      </section>

      <div className="sr-kpi-grid">
        <div className="sr-kpi">
          <span>Displayed conflicts</span>
          <strong>{conflicts.length}</strong>
          <p>Based on selected filters</p>
        </div>
        <div className="sr-kpi is-danger">
          <span>Mandatory conflicts</span>
          <strong>{mandatoryCount}</strong>
          <p>Scheduling constraints and coverage gaps</p>
        </div>
        <div className="sr-kpi is-warning">
          <span>Preference warnings</span>
          <strong>{warningCount}</strong>
          <p>Soft scheduling preferences</p>
        </div>
        <div className="sr-kpi">
          <span>Unresolved</span>
          <strong>{unresolvedCount}</strong>
          <p>Conflicts still requiring attention</p>
        </div>
      </div>

      <section className="sr-card">
        <div className="sr-card-head">
          <div>
            <h2>Conflict register</h2>
            <p>Review each issue and its available resolution suggestions.</p>
          </div>
        </div>

        {loading ? (
          <LoadingState label="Refreshing conflicts..." />
        ) : !selectedRoster ? (
          <EmptyState
            title="No roster available"
            detail="Generate a roster before reviewing its conflicts."
          />
        ) : !conflicts.length ? (
          <EmptyState
            title="No conflicts found"
            detail="No records match the selected roster and filters."
          />
        ) : (
          <div className="sr-table-wrap">
            <table className="sr-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Severity</th>
                  <th>Conflict</th>
                  <th>Details</th>
                  <th>Status</th>
                  <th>Suggested resolutions</th>
                </tr>
              </thead>
              <tbody>
                {conflicts.map((conflict) => {
                  const suggestions = conflict.suggested_resolutions || [];

                  return (
                    <tr key={conflict.id}>
                      <td>
                        {conflict.conflict_date
                          ? formatDate(conflict.conflict_date)
                          : "—"}
                      </td>
                      <td>
                        <Badge
                          tone={
                            conflict.severity === "MANDATORY"
                              ? "danger"
                              : "warning"
                          }
                        >
                          {humanize(conflict.severity)}
                        </Badge>
                      </td>
                      <td>
                        <strong>{humanize(conflict.conflict_type)}</strong>
                      </td>
                      <td>
                        <div>{conflict.message}</div>
                        {conflict.employee_id && (
                          <div className="sr-muted">
                            Employee ID: {conflict.employee_id}
                          </div>
                        )}
                        {conflict.brand_id && (
                          <div className="sr-muted">
                            Brand ID: {conflict.brand_id}
                          </div>
                        )}
                      </td>
                      <td>
                        <Badge tone={conflict.is_resolved ? "success" : "neutral"}>
                          {conflict.is_resolved ? "Resolved" : "Open"}
                        </Badge>
                      </td>
                      <td>
                        {conflict.is_resolved ? (
                          <span className="sr-muted">Already resolved</span>
                        ) : suggestions.length ? (
                          <div className="sr-conflict-suggestions">
                            {suggestions.map((suggestion, index) => (
                              <div key={index} className="sr-conflict-suggestion">
                                <div>{suggestionLabel(suggestion)}</div>

                                {canManage && (
                                  <Button
                                    variant="primary"
                                    busy={resolvingId === conflict.id}
                                    disabled={resolvingId !== null}
                                    onClick={() => resolveConflict(conflict, index)}
                                  >
                                    Apply
                                  </Button>
                                )}
                              </div>
                            ))}
                          </div>
                        ) : (
                          <span className="sr-muted">
                            No automatic suggestion available
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
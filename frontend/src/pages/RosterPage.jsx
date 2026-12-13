
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { ROSTER_LEVELS } from "../constants";
import RosterBoard from "../components/RosterBoard";
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  Field,
  LoadingState,
  Modal,
  SelectInput,
  Tabs,
  TextArea,
  TextInput,
} from "../components/ui";
import {
  addDays,
  dayShortLabel,
  formatDate,
  formatDateTime,
  formatMonth,
  formatTime,
  humanize,
  mondayOnOrBefore,
  statusTone,
} from "../utils/format";

function indexBy(items, keyFn) {
  const map = new Map();
  items.forEach((item) => {
    const key = keyFn(item);
    const current = map.get(key);
    if (current) current.push(item);
    else map.set(key, [item]);
  });
  return map;
}

function coverageOf(processDays, allocations) {
  const counts = new Map();
  allocations.forEach((item) => {
    const key = `${item.brand_process_id}|${item.date}`;
    counts.set(key, (counts.get(key) || 0) + 1);
  });
  let operating = 0;
  let covered = 0;
  processDays.forEach((day) => {
    if (!day.is_operating) return;
    operating += 1;
    const got = counts.get(`${day.brand_process_id}|${day.date}`) || 0;
    if (got >= day.required_min_staff) covered += 1;
  });
  return { operating, covered, gaps: operating - covered };
}

export default function RosterPage({ user }) {
  const canManageOperations = ["ADMIN", "MANAGER"].includes(user?.role);

  const [params, setParams] = useSearchParams();
  const [rosters, setRosters] = useState([]);
  const [pods, setPods] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [view, setView] = useState(null);
  const [conflicts, setConflicts] = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingView, setLoadingView] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [level, setLevel] = useState("company");
  const [filters, setFilters] = useState({
    employeeId: "",
    podId: "",
    brandId: "",
    processId: "",
    date: "",
  });
  const [weekStart, setWeekStart] = useState("");
  const [generateOpen, setGenerateOpen] = useState(false);
  const [generateForm, setGenerateForm] = useState({
    roster_month: "2027-01",
    generated_by: "Operations Manager",
  });
  const [inspector, setInspector] = useState(null);
  const [editForm, setEditForm] = useState({
    employee_id: "",
    action: "ADD",
    reason: "",
  });

  const selectedId = Number(params.get("id")) || null;

  async function loadRosters(selectId) {
    const response = await api.rosters.list();
    const rows = response.data || [];
    setRosters(rows);
    const nextId = selectId || selectedId || rows[0]?.id;
    if (nextId && String(nextId) !== params.get("id")) {
      setParams({ id: String(nextId) }, { replace: true });
    }
    return rows;
  }

  useEffect(() => {
    let active = true;
    Promise.all([api.rosters.list(), api.pods.list(), api.employees.list()])
      .then(([rosterRes, podRes, employeeRes]) => {
        if (!active) return;
        const rows = rosterRes.data || [];
        setRosters(rows);
        setPods(podRes.data || []);
        setEmployees(employeeRes.data || []);
        if (!params.get("id") && rows[0]) {
          setParams({ id: String(rows[0].id) }, { replace: true });
        }
        if (rows[0]?.roster_month) {
          setGenerateForm((current) => ({
            ...current,
            roster_month: rows[0].roster_month,
          }));
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingList(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedId) return undefined;
    let active = true;
    setLoadingView(true);
    setError("");
    Promise.all([
      api.rosters.view(selectedId, { level: "company" }),
      api.rosters.conflicts(selectedId),
    ])
      .then(([viewRes, conflictRes]) => {
        if (!active) return;
        setView(viewRes.data);
        setConflicts(conflictRes.data || []);
        const dates = [
          ...new Set((viewRes.data.employee_days || []).map((day) => day.date)),
        ].sort();
        if (dates.length) setWeekStart(mondayOnOrBefore(dates[0]));
        setInspector(null);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingView(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const roster = view?.roster || rosters.find((item) => item.id === selectedId);

  const editable =
    canManageOperations && roster && roster.status !== "PUBLISHED";

  const model = useMemo(() => {
    if (!view) return null;
    const podName = new Map(pods.map((pod) => [pod.id, pod.name]));
    let allocations = view.allocations || [];
    let employeeDays = view.employee_days || [];
    let processDays = view.process_days || [];

    if (filters.podId) {
      allocations = allocations.filter(
        (item) => String(item.pod_id) === filters.podId
      );
      employeeDays = employeeDays.filter(
        (item) => String(item.pod_id) === filters.podId
      );
      const allowed = new Set(
        allocations.map((item) => item.brand_process_id)
      );
      processDays = processDays.filter(
        (item) =>
          allowed.has(item.brand_process_id) ||
          allocations.some((row) => row.brand_id === item.brand_id)
      );
    }
    if (filters.brandId) {
      allocations = allocations.filter(
        (item) => String(item.brand_id) === filters.brandId
      );
      processDays = processDays.filter(
        (item) => String(item.brand_id) === filters.brandId
      );
    }
    if (filters.processId) {
      allocations = allocations.filter(
        (item) => String(item.brand_process_id) === filters.processId
      );
      processDays = processDays.filter(
        (item) => String(item.brand_process_id) === filters.processId
      );
    }
    if (filters.employeeId) {
      allocations = allocations.filter(
        (item) => String(item.employee_id) === filters.employeeId
      );
      employeeDays = employeeDays.filter(
        (item) => String(item.employee_id) === filters.employeeId
      );
    }
    if (filters.date) {
      allocations = allocations.filter(
        (item) => item.date === filters.date
      );
      employeeDays = employeeDays.filter(
        (item) => item.date === filters.date
      );
      processDays = processDays.filter(
        (item) => item.date === filters.date
      );
    }

    const employeeMap = new Map();
    employeeDays.forEach((day) => {
      if (!employeeMap.has(day.employee_id)) {
        employeeMap.set(day.employee_id, {
          id: day.employee_id,
          name: day.employee_name,
          code: day.employee_code,
          podId: day.pod_id,
          podName: podName.get(day.pod_id) || "",
        });
      }
    });
    let employeeRows = [...employeeMap.values()].sort((a, b) =>
      `${a.podName}${a.name}`.localeCompare(`${b.podName}${b.name}`)
    );
    if (filters.brandId || filters.processId) {
      const involved = new Set(
        allocations.map((item) => item.employee_id)
      );
      employeeRows = employeeRows.filter((row) => involved.has(row.id));
    }

    const processMap = new Map();
    processDays.forEach((day) => {
      if (!processMap.has(day.brand_process_id)) {
        const sample = allocations.find(
          (item) => item.brand_process_id === day.brand_process_id
        );
        processMap.set(day.brand_process_id, {
          id: day.brand_process_id,
          name: day.process_name,
          brandId: day.brand_id,
          brandName: day.brand_name,
          podName: sample?.pod_name || "",
        });
      }
    });
    const processRows = [...processMap.values()].sort((a, b) =>
      `${a.brandName}${a.name}`.localeCompare(`${b.brandName}${b.name}`)
    );

    const brands = [
      ...new Map(
        processRows.map((row) => [row.brandId, row.brandName])
      ).entries(),
    ].map(([id, name]) => ({ id, name }));

    return {
      allocations,
      employeeDays,
      processDays,
      employeeRows,
      processRows,
      brands,
      dayByEmployee: new Map(
        employeeDays.map((day) => [
          `${day.employee_id}|${day.date}`,
          day,
        ])
      ),
      dayByProcess: new Map(
        processDays.map((day) => [
          `${day.brand_process_id}|${day.date}`,
          day,
        ])
      ),
      allocByEmployee: indexBy(
        allocations,
        (item) => `${item.employee_id}|${item.date}`
      ),
      allocByProcess: indexBy(
        allocations,
        (item) => `${item.brand_process_id}|${item.date}`
      ),
      coverage: coverageOf(processDays, allocations),
    };
  }, [view, filters, pods]);

  const allDates = useMemo(() => {
    if (!view) return [];
    return [
      ...new Set(
        (view.employee_days || []).map((day) => day.date)
      ),
    ].sort();
  }, [view]);

  const visibleDates = useMemo(() => {
    if (filters.date) return [filters.date];
    if (!weekStart) return allDates.slice(0, 7);
    const end = addDays(weekStart, 6);
    return allDates.filter(
      (date) => date >= weekStart && date <= end
    );
  }, [allDates, weekStart, filters.date]);

  const conflictFlags = useMemo(() => {
    const map = new Map();
    conflicts
      .filter((item) => !item.is_resolved)
      .forEach((item) => {
        const flag =
          item.severity === "MANDATORY" ? "mandatory" : "preference";
        if (item.employee_id) {
          const key = `employee:${item.employee_id}|${item.conflict_date}`;
          const current = map.get(key) || {};
          current[flag] = true;
          map.set(key, current);
        }
        if (item.brand_process_id) {
          const key = `process:${item.brand_process_id}|${item.conflict_date}`;
          const current = map.get(key) || {};
          current[flag] = true;
          map.set(key, current);
        }
      });
    return map;
  }, [conflicts]);

  const unresolvedMandatory = conflicts.filter(
    (item) =>
      item.severity === "MANDATORY" && !item.is_resolved
  ).length;

  async function runAction(name, work, success) {
    if (!canManageOperations) return;

    setBusy(name);
    setError("");
    setNotice("");
    try {
      const result = await work();
      setNotice(success(result));
      await loadRosters(result?.data?.id);
      if (selectedId) {
        const [viewRes, conflictRes] = await Promise.all([
          api.rosters.view(
            result?.data?.id || selectedId,
            { level: "company" }
          ),
          api.rosters.conflicts(result?.data?.id || selectedId),
        ]);
        setView(viewRes.data);
        setConflicts(conflictRes.data || []);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  function openEmployeeCell(row, date) {
    setInspector({ kind: "employee", row, date });
    setEditForm({
      employee_id: String(row.id),
      action: "ADD",
      reason: "",
    });
  }

  function openProcessCell(row, date) {
    setInspector({ kind: "process", row, date });
    setEditForm({
      employee_id: "",
      action: "ADD",
      reason: "",
    });
  }

  const inspectorAllocations = useMemo(() => {
    if (!inspector || !model) return [];
    if (inspector.kind === "employee") {
      return (
        model.allocByEmployee.get(
          `${inspector.row.id}|${inspector.date}`
        ) || []
      );
    }
    return (
      model.allocByProcess.get(
        `${inspector.row.id}|${inspector.date}`
      ) || []
    );
  }, [inspector, model]);

  const inspectorDay =
    inspector && model
      ? inspector.kind === "employee"
        ? model.dayByEmployee.get(
            `${inspector.row.id}|${inspector.date}`
          )
        : model.dayByProcess.get(
            `${inspector.row.id}|${inspector.date}`
          )
      : null;

  const inspectorConflicts = conflicts.filter((item) => {
    if (
      !inspector ||
      item.is_resolved ||
      item.conflict_date !== inspector.date
    ) {
      return false;
    }
    if (inspector.kind === "employee") {
      return item.employee_id === inspector.row.id;
    }
    return item.brand_process_id === inspector.row.id;
  });

  if (loadingList) {
    return <LoadingState label="Loading rosters…" />;
  }

  return (
    <div className="sr-stack">
      {error && (
        <Alert tone="danger" onClose={() => setError("")}>
          {error}
        </Alert>
      )}
      {notice && (
        <Alert tone="success" onClose={() => setNotice("")}>
          {notice}
        </Alert>
      )}

      {roster && unresolvedMandatory > 0 && (
        <Alert tone="warning">
          Version {roster.version} has {unresolvedMandatory} unresolved
          mandatory conflict
          {unresolvedMandatory === 1 ? "" : "s"}. It cannot be published
          until they are resolved.
          <Link to={`/conflicts?id=${roster.id}`}>
            {" "}Review conflicts
          </Link>
        </Alert>
      )}

      <section className="sr-card">
        <div className="sr-card-body sr-stack">
          <div className="sr-toolbar">
            <Field label="Roster">
              <SelectInput
                value={selectedId || ""}
                onChange={(event) =>
                  setParams({ id: event.target.value })
                }
              >
                {!rosters.length && (
                  <option value="">No rosters</option>
                )}
                {rosters.map((item) => (
                  <option key={item.id} value={item.id}>
                    {formatMonth(item.roster_month)} · v{item.version} ·{" "}
                    {humanize(item.status)}
                  </option>
                ))}
              </SelectInput>
            </Field>

            {canManageOperations && (
              <div className="sr-actions">
                <Button
                  variant="primary"
                  onClick={() => setGenerateOpen(true)}
                >
                  Generate roster
                </Button>

                <Button
                  busy={busy === "validate"}
                  disabled={!selectedId}
                  onClick={() =>
                    runAction(
                      "validate",
                      () => api.rosters.validate(selectedId),
                      (result) =>
                        `Validation finished. ${result.data.hard_conflict_count} mandatory and ${result.data.soft_warning_count} preference items.`
                    )
                  }
                >
                  Validate
                </Button>

                <Button
                  busy={busy === "publish"}
                  disabled={
                    !selectedId ||
                    unresolvedMandatory > 0 ||
                    roster?.status === "PUBLISHED"
                  }
                  onClick={() =>
                    runAction(
                      "publish",
                      () => api.rosters.publish(selectedId),
                      () => "Roster published."
                    )
                  }
                >
                  Publish
                </Button>

                <Button
                  busy={busy === "revise"}
                  disabled={roster?.status !== "PUBLISHED"}
                  onClick={() =>
                    runAction(
                      "revise",
                      () =>
                        api.rosters.revise(selectedId, {
                          generated_by: "Operations Manager",
                        }),
                      (result) =>
                        `Draft revision v${result.data.version} created.`
                    )
                  }
                >
                  Create revision
                </Button>
              </div>
            )}
          </div>

          {roster && (
            <div className="sr-meta">
              <div>
                <span>Month</span>
                <strong>{formatMonth(roster.roster_month)}</strong>
              </div>
              <div>
                <span>Version</span>
                <strong>v{roster.version}</strong>
              </div>
              <div>
                <span>Status</span>
                <strong>
                  <Badge tone={statusTone(roster.status)}>
                    {humanize(roster.status)}
                  </Badge>
                </strong>
              </div>
              <div>
                <span>Mandatory</span>
                <strong>{unresolvedMandatory}</strong>
              </div>
              <div>
                <span>Warnings</span>
                <strong>
                  {
                    conflicts.filter(
                      (item) =>
                        item.severity === "PREFERENCE" &&
                        !item.is_resolved
                    ).length
                  }
                </strong>
              </div>
              <div>
                <span>Generated</span>
                <strong>{formatDateTime(roster.generated_at)}</strong>
              </div>
            </div>
          )}
        </div>
      </section>

      <section className="sr-card">
        <div className="sr-card-head">
          <Tabs
            tabs={ROSTER_LEVELS}
            value={level}
            onChange={setLevel}
          />
          {model && (
            <p>
              Coverage {model.coverage.covered}/
              {model.coverage.operating} operating process-days
              {model.coverage.gaps
                ? ` · ${model.coverage.gaps} below minimum`
                : ""}
            </p>
          )}
        </div>

        <div className="sr-card-body sr-stack">
          <div className="sr-filters">
            <Field label="Employee">
              <SelectInput
                value={filters.employeeId}
                onChange={(event) =>
                  setFilters((current) => ({
                    ...current,
                    employeeId: event.target.value,
                  }))
                }
              >
                <option value="">All employees</option>
                {employees.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.full_name}
                  </option>
                ))}
              </SelectInput>
            </Field>

            <Field label="Pod">
              <SelectInput
                value={filters.podId}
                onChange={(event) =>
                  setFilters((current) => ({
                    ...current,
                    podId: event.target.value,
                  }))
                }
              >
                <option value="">All pods</option>
                {pods.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </SelectInput>
            </Field>

            <Field label="Brand">
              <SelectInput
                value={filters.brandId}
                onChange={(event) =>
                  setFilters((current) => ({
                    ...current,
                    brandId: event.target.value,
                    processId: "",
                  }))
                }
              >
                <option value="">All brands</option>
                {(model?.brands || []).map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </SelectInput>
            </Field>

            <Field label="Process">
              <SelectInput
                value={filters.processId}
                onChange={(event) =>
                  setFilters((current) => ({
                    ...current,
                    processId: event.target.value,
                  }))
                }
              >
                <option value="">All processes</option>
                {(model?.processRows || [])
                  .filter(
                    (item) =>
                      !filters.brandId ||
                      String(item.brandId) === filters.brandId
                  )
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.brandName} · {item.name}
                    </option>
                  ))}
              </SelectInput>
            </Field>

            <Field label="Date">
              <TextInput
                type="date"
                value={filters.date}
                onChange={(event) =>
                  setFilters((current) => ({
                    ...current,
                    date: event.target.value,
                  }))
                }
              />
            </Field>

            {!filters.date && (
              <div className="sr-actions">
                <Button
                  onClick={() =>
                    setWeekStart((current) =>
                      addDays(current || allDates[0], -7)
                    )
                  }
                  disabled={
                    !weekStart ||
                    !allDates.length ||
                    weekStart <= mondayOnOrBefore(allDates[0])
                  }
                >
                  Previous week
                </Button>

                <Button
                  onClick={() =>
                    setWeekStart((current) =>
                      addDays(current || allDates[0], 7)
                    )
                  }
                  disabled={
                    !weekStart ||
                    !allDates.length ||
                    addDays(weekStart, 7) >
                      allDates[allDates.length - 1]
                  }
                >
                  Next week
                </Button>
              </div>
            )}
          </div>

          <div className="sr-legend-row">
            <span>
              <i
                className="sr-swatch"
                style={{ background: "#e7f0fa" }}
              />{" "}
              Assignment
            </span>
            <span>
              <i
                className="sr-swatch"
                style={{ background: "#eef2f6" }}
              />{" "}
              Weekly off
            </span>
            <span>
              <i
                className="sr-swatch"
                style={{ background: "#fdecec" }}
              />{" "}
              Leave or gap
            </span>
            <span>
              <i
                className="sr-swatch"
                style={{ background: "#f3e8fb" }}
              />{" "}
              Comp off
            </span>
            <span>
              <i
                className="sr-swatch"
                style={{ background: "#fff1e6" }}
              />{" "}
              Unavailable
            </span>
            <span>
              <i
                className="sr-swatch"
                style={{ background: "#e7f6ee" }}
              />{" "}
              Holiday or covered
            </span>
            <span>
              Solid outline: mandatory conflict. Dashed cell: backup
              allocation.
            </span>
          </div>
        </div>

        {loadingView && (
          <LoadingState label="Loading roster allocations…" />
        )}

        {!loadingView && !roster && (
          <EmptyState
            title="No roster selected"
            detail="Generate a monthly roster to view company, pod, brand, process, and employee schedules."
          />
        )}

        {!loadingView && model && visibleDates.length > 0 && (
          <RosterBoard
            mode={level}
            dates={visibleDates}
            employees={model.employeeRows}
            processes={model.processRows}
            dayByEmployee={model.dayByEmployee}
            dayByProcess={model.dayByProcess}
            allocByEmployee={model.allocByEmployee}
            allocByProcess={model.allocByProcess}
            conflicts={conflictFlags}
            onEmployeeCell={openEmployeeCell}
            onProcessCell={openProcessCell}
          />
        )}

        {!loadingView &&
          model &&
          (level === "brand" || level === "process") &&
          !model.processRows.length && (
            <EmptyState title="No processes in this filter" />
          )}

        {!loadingView &&
          model &&
          level !== "brand" &&
          level !== "process" &&
          !model.employeeRows.length && (
            <EmptyState title="No employees in this filter" />
          )}
      </section>

      {generateOpen && canManageOperations && (
        <Modal
          title="Generate monthly roster"
          onClose={() => setGenerateOpen(false)}
          footer={
            <>
              <Button onClick={() => setGenerateOpen(false)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                busy={busy === "generate"}
                onClick={() =>
                  runAction(
                    "generate",
                    () => api.rosters.generate(generateForm),
                    (result) => {
                      setGenerateOpen(false);
                      return `Generated ${formatMonth(result.data.roster_month)} version ${result.data.version}.`;
                    }
                  )
                }
              >
                Generate
              </Button>
            </>
          }
        >
          <div className="sr-stack">
            <p className="sr-muted">
              This creates a new version and keeps existing roster
              records. Scheduling rules are unchanged.
            </p>

            <Field label="Month">
              <TextInput
                type="month"
                value={generateForm.roster_month}
                onChange={(event) =>
                  setGenerateForm((current) => ({
                    ...current,
                    roster_month: event.target.value,
                  }))
                }
              />
            </Field>

            <Field label="Generated by">
              <TextInput
                value={generateForm.generated_by}
                onChange={(event) =>
                  setGenerateForm((current) => ({
                    ...current,
                    generated_by: event.target.value,
                  }))
                }
              />
            </Field>
          </div>
        </Modal>
      )}

      {inspector && (
        <Modal
          title={
            inspector.kind === "employee"
              ? `${inspector.row.name} · ${formatDate(inspector.date)}`
              : `${inspector.row.brandName} · ${inspector.row.name}`
          }
          onClose={() => setInspector(null)}
          wide
        >
          <div className="sr-stack">
            {inspector.kind === "employee" && inspectorDay && (
              <div className="sr-inline">
                <Badge>
                  {humanize(inspectorDay.day_status)}
                </Badge>
                <span className="sr-muted">
                  {dayShortLabel(inspectorDay.day_status) || "Available"} ·
                  source {humanize(inspectorDay.off_source)}
                  {inspectorDay.is_manual_override
                    ? " · manual override"
                    : ""}
                </span>
              </div>
            )}

            {inspector.kind === "process" && inspectorDay && (
              <div className="sr-inline">
                <Badge
                  tone={
                    inspectorDay.is_operating ? "info" : "neutral"
                  }
                >
                  {inspectorDay.is_operating
                    ? "Operating"
                    : humanize(inspectorDay.closed_reason)}
                </Badge>
                <span className="sr-muted">
                  Minimum staff {inspectorDay.required_min_staff}
                  {inspectorDay.holiday_name
                    ? ` · ${inspectorDay.holiday_name}`
                    : ""}
                </span>
              </div>
            )}

            <div className="sr-detail-list">
              {inspectorAllocations.length === 0 && (
                <p className="sr-muted">
                  No allocation on this cell.
                </p>
              )}

              {inspectorAllocations.map((item) => (
                <div
                  className="sr-detail-item"
                  key={`${item.employee_id}-${item.brand_process_id}`}
                >
                  <div>
                    <strong>
                      {item.employee_name} · {item.brand_name}
                    </strong>
                    <div className="sr-muted">
                      {item.process_name} ·{" "}
                      {formatTime(item.shift_start_time)}–
                      {formatTime(item.shift_end_time)} · workload{" "}
                      {item.workload_used}
                      {item.is_backup_allocation ? " · backup" : ""} ·{" "}
                      {humanize(item.allocation_source)}
                    </div>
                  </div>

                  {editable && (
                    <Button
                      busy={
                        busy ===
                        `remove-${item.employee_id}-${item.brand_process_id}`
                      }
                      onClick={() =>
                        runAction(
                          `remove-${item.employee_id}-${item.brand_process_id}`,
                          () =>
                            api.rosters.manualEdit(selectedId, {
                              work_date: inspector.date,
                              brand_process_id: item.brand_process_id,
                              employee_id: item.employee_id,
                              action: "REMOVE",
                              reject_on_mandatory: false,
                            }),
                          () =>
                            "Allocation removed and roster revalidated."
                        )
                      }
                    >
                      Remove
                    </Button>
                  )}
                </div>
              ))}
            </div>

            {inspectorConflicts.length > 0 && (
              <div className="sr-stack">
                <strong>Conflicts on this cell</strong>

                {inspectorConflicts.map((item) => (
                  <div key={item.id} className="sr-detail-item">
                    <div>
                      <Badge
                        tone={
                          item.severity === "MANDATORY"
                            ? "danger"
                            : "warning"
                        }
                      >
                        {humanize(item.severity)}
                      </Badge>{" "}
                      {humanize(item.conflict_type)}
                      <div className="sr-muted">
                        {item.message}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {editable &&
              inspector.kind === "process" &&
              inspectorDay?.is_operating && (
                <form
                  className="sr-stack"
                  onSubmit={(event) => {
                    event.preventDefault();
                    runAction(
                      "add",
                      () =>
                        api.rosters.manualEdit(selectedId, {
                          work_date: inspector.date,
                          brand_process_id: inspector.row.id,
                          employee_id: Number(editForm.employee_id),
                          action: "ADD",
                          reject_on_mandatory: true,
                        }),
                      () =>
                        "Assignment added and roster revalidated."
                    );
                  }}
                >
                  <strong>Add assignment</strong>

                  <Field label="Employee">
                    <SelectInput
                      required
                      value={editForm.employee_id}
                      onChange={(event) =>
                        setEditForm((current) => ({
                          ...current,
                          employee_id: event.target.value,
                        }))
                      }
                    >
                      <option value="">Select employee</option>
                      {employees
                        .filter((item) => item.is_active)
                        .map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.full_name} · {item.employee_code}
                          </option>
                        ))}
                    </SelectInput>
                  </Field>

                  <Button
                    type="submit"
                    variant="primary"
                    busy={busy === "add"}
                    disabled={!editForm.employee_id}
                  >
                    Add to this process
                  </Button>

                  <p className="sr-muted">
                    The scheduler rejects the change if it creates a
                    new mandatory conflict.
                  </p>
                </form>
              )}

            {editable && inspector.kind === "employee" && (
              <form
                className="sr-stack"
                onSubmit={(event) => {
                  event.preventDefault();
                  runAction(
                    "unavailable",
                    () =>
                      api.rosters.unavailability(selectedId, {
                        employee_id: inspector.row.id,
                        start_date: inspector.date,
                        end_date: inspector.date,
                        reason: editForm.reason || null,
                      }),
                    () =>
                      "Employee marked unavailable for this date. Roster revalidated."
                  );
                }}
              >
                <strong>Mark unavailable</strong>

                <Field label="Reason">
                  <TextArea
                    value={editForm.reason}
                    onChange={(event) =>
                      setEditForm((current) => ({
                        ...current,
                        reason: event.target.value,
                      }))
                    }
                  />
                </Field>

                <Button
                  type="submit"
                  busy={busy === "unavailable"}
                >
                  Mark unavailable on {formatDate(inspector.date)}
                </Button>
              </form>
            )}

            {!editable && (
              <p className="sr-muted">
                {roster?.status === "PUBLISHED"
                  ? "Published rosters are locked. Create a revision before editing."
                  : "You have read-only access to this roster."}
              </p>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}

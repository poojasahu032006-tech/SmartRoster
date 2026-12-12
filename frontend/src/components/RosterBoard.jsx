import { Fragment } from "react";
import { dayShortLabel, dayTone, formatDate, weekdayLabel } from "../utils/format";

function conflictClass(flags) {
  if (!flags) return "";
  if (flags.mandatory) return "has-mandatory";
  if (flags.preference) return "has-preference";
  return "";
}

function EmployeeCell({ day, allocations, conflict, onClick }) {
  const tone = day ? dayTone(day.day_status) : "idle";
  let label = day ? dayShortLabel(day.day_status) : "";
  if (day?.day_status === "WORKING") {
    const codes = [...new Set(allocations.map((item) => item.brand_code || item.process_name))];
    label = codes.length ? (codes.length === 1 ? codes[0] : `${codes[0]} +${codes.length - 1}`) : "Work";
  }
  const backup = allocations.some((item) => item.is_backup_allocation);
  const title = [
    day?.day_status,
    ...allocations.map(
      (item) =>
        `${item.brand_name} · ${item.process_name} ${item.shift_start_time?.slice(0, 5)}-${item.shift_end_time?.slice(0, 5)}`
    ),
  ]
    .filter(Boolean)
    .join("\n");

  return (
    <button
      type="button"
      className={`sr-cell is-${tone} ${backup ? "is-backup" : ""} ${conflictClass(conflict)}`}
      title={title}
      onClick={onClick}
    >
      <span>{label}</span>
    </button>
  );
}

function ProcessCell({ day, allocations, conflict, onClick }) {
  if (!day) {
    return (
      <button type="button" className="sr-cell" onClick={onClick}>
        <span />
      </button>
    );
  }
  if (!day.is_operating) {
    const label = day.closed_reason === "PUBLIC_HOLIDAY" ? "Holiday" : "Closed";
    return (
      <button type="button" className="sr-cell is-closed" title={day.holiday_name || day.closed_reason || label} onClick={onClick}>
        <span>{label}</span>
      </button>
    );
  }
  const required = day.required_min_staff || 0;
  const covered = allocations.length >= required && required > 0 ? "is-covered" : allocations.length < required ? "is-gap" : "is-work";
  const names = allocations.map((item) => item.employee_name).join(", ");
  return (
    <button
      type="button"
      className={`sr-cell ${covered} ${conflictClass(conflict)}`}
      title={names || "No allocation"}
      onClick={onClick}
    >
      <span>
        {allocations.length}/{required}
      </span>
    </button>
  );
}

export default function RosterBoard({
  mode,
  dates,
  employees,
  processes,
  dayByEmployee,
  dayByProcess,
  allocByEmployee,
  allocByProcess,
  conflicts,
  onEmployeeCell,
  onProcessCell,
}) {
  const processMode = mode === "brand" || mode === "process";
  const rows = processMode ? processes : employees;

  if (!dates.length || !rows.length) {
    return null;
  }

  let lastGroup = null;

  return (
    <div className="sr-matrix-wrap">
      <table className="sr-matrix">
        <thead>
          <tr>
            <th className="is-sticky">{processMode ? "Process" : "Employee"}</th>
            {dates.map((date) => (
              <th key={date}>
                {weekdayLabel(date)}
                <br />
                {formatDate(date).slice(0, 6)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const group = processMode ? row.brandName : mode === "pod" ? row.podName : null;
            const showGroup = group && group !== lastGroup;
            if (showGroup) lastGroup = group;
            return (
              <Fragment key={`${mode}-${row.id}`}>
                {showGroup && (
                  <tr className="sr-group">
                    <td colSpan={dates.length + 1}>{group}</td>
                  </tr>
                )}
                <tr>
                  <td className="is-sticky">
                    {processMode ? (
                      <div className="sr-process-label">
                        <strong>{row.name}</strong>
                        <small>
                          {row.brandName}
                          {row.podName ? ` · ${row.podName}` : ""}
                        </small>
                      </div>
                    ) : (
                      <div className="sr-person">
                        <strong>{row.name}</strong>
                        <small>
                          {row.code}
                          {row.podName ? ` · ${row.podName}` : ""}
                        </small>
                      </div>
                    )}
                  </td>
                  {dates.map((date) => (
                    <td key={date}>
                      {processMode ? (
                        <ProcessCell
                          day={dayByProcess.get(`${row.id}|${date}`)}
                          allocations={allocByProcess.get(`${row.id}|${date}`) || []}
                          conflict={conflicts.get(`process:${row.id}|${date}`)}
                          onClick={() => onProcessCell(row, date)}
                        />
                      ) : (
                        <EmployeeCell
                          day={dayByEmployee.get(`${row.id}|${date}`)}
                          allocations={allocByEmployee.get(`${row.id}|${date}`) || []}
                          conflict={conflicts.get(`employee:${row.id}|${date}`)}
                          onClick={() => onEmployeeCell(row, date)}
                        />
                      )}
                    </td>
                  ))}
                </tr>
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

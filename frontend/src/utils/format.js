export function humanize(value) {
  if (value === null || value === undefined || value === "") return "—";
  return String(value)
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/\b[a-z]/g, (char) => char.toUpperCase());
}

export function parseIsoDate(iso) {
  const [year, month, day] = String(iso).slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day);
}

export function toIsoDate(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function formatDate(iso) {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(parseIsoDate(iso));
}

export function formatMonth(yearMonth) {
  if (!yearMonth) return "—";
  const [year, month] = yearMonth.split("-").map(Number);
  return new Date(year, month - 1, 1).toLocaleDateString("en-GB", {
    month: "long",
    year: "numeric",
  });
}

export function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function formatTime(value) {
  if (!value) return "—";
  return String(value).slice(0, 5);
}

export function weekdayLabel(iso) {
  return new Intl.DateTimeFormat("en-GB", { weekday: "short" }).format(parseIsoDate(iso));
}

export function mondayOnOrBefore(iso) {
  const date = parseIsoDate(iso);
  const day = date.getDay();
  const diff = day === 0 ? -6 : 1 - day;
  date.setDate(date.getDate() + diff);
  return toIsoDate(date);
}

export function addDays(iso, amount) {
  const date = parseIsoDate(iso);
  date.setDate(date.getDate() + amount);
  return toIsoDate(date);
}

export function statusTone(status) {
  switch (status) {
    case "PUBLISHED":
    case "VALID":
    case "APPROVED":
      return "success";
    case "HAS_CONFLICTS":
    case "MANDATORY":
    case "UNCOVERED_PROCESS":
    case "UNDERSTAFFED":
      return "danger";
    case "DRAFT":
    case "PREFERENCE":
    case "PENDING":
      return "warning";
    case "CANCELLED":
      return "neutral";
    default:
      return "info";
  }
}

export function dayTone(status) {
  switch (status) {
    case "WORKING":
      return "work";
    case "WEEKLY_OFF":
      return "off";
    case "PLANNED_LEAVE":
      return "leave";
    case "COMP_OFF":
      return "comp";
    case "UNAVAILABLE":
      return "unavailable";
    case "HOLIDAY_OFF":
      return "holiday";
    default:
      return "idle";
  }
}

export function dayShortLabel(status) {
  switch (status) {
    case "WEEKLY_OFF":
      return "Off";
    case "PLANNED_LEAVE":
      return "Leave";
    case "COMP_OFF":
      return "Comp";
    case "UNAVAILABLE":
      return "Out";
    case "HOLIDAY_OFF":
      return "Holiday";
    case "WORKING":
      return "Work";
    case "IDLE_AVAILABLE":
      return "";
    default:
      return humanize(status);
  }
}

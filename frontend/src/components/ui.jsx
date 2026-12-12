import { useEffect } from "react";
import { WEEKDAYS } from "../constants";
import { humanize } from "../utils/format";
import Icon from "./Icons";

export function Button({
  children,
  variant = "secondary",
  type = "button",
  busy = false,
  className = "",
  disabled,
  ...props
}) {
  return (
    <button
      type={type}
      className={`sr-btn sr-btn-${variant} ${className}`.trim()}
      disabled={disabled || busy}
      {...props}
    >
      {busy ? "Working…" : children}
    </button>
  );
}

export function Badge({ tone = "neutral", children }) {
  return <span className={`sr-badge sr-badge-${tone}`}>{children}</span>;
}

export function Alert({ tone = "info", children, onClose }) {
  if (!children) return null;
  return (
    <div className={`sr-alert sr-alert-${tone}`} role={tone === "danger" ? "alert" : "status"}>
      <div>{children}</div>
      {onClose && (
        <button type="button" className="sr-alert-close" onClick={onClose} aria-label="Dismiss">
          <Icon name="close" size={16} />
        </button>
      )}
    </div>
  );
}

export function LoadingState({ label = "Loading…" }) {
  return (
    <div className="sr-state">
      <span className="sr-spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({ title, detail, action }) {
  return (
    <div className="sr-state sr-empty">
      <strong>{title}</strong>
      {detail && <p>{detail}</p>}
      {action}
    </div>
  );
}

export function Modal({ title, children, onClose, footer, wide = false }) {
  useEffect(() => {
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKey(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  return (
    <div className="sr-modal-root" onMouseDown={onClose}>
      <div
        className={`sr-modal ${wide ? "is-wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="sr-modal-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="sr-modal-head">
          <h2 id="sr-modal-title">{title}</h2>
          <button type="button" className="sr-icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="close" />
          </button>
        </header>
        <div className="sr-modal-body">{children}</div>
        {footer && <footer className="sr-modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}

export function Field({ label, hint, error, children, className = "" }) {
  return (
    <label className={`sr-field ${className}`.trim()}>
      <span>{label}</span>
      {children}
      {error ? <small className="is-error">{error}</small> : hint && <small>{hint}</small>}
    </label>
  );
}

export function TextInput(props) {
  return <input className="sr-input" {...props} />;
}

export function SelectInput({ children, ...props }) {
  return (
    <select className="sr-input" {...props}>
      {children}
    </select>
  );
}

export function TextArea(props) {
  return <textarea className="sr-input sr-textarea" {...props} />;
}

export function WeekdayField({ value = [], onChange }) {
  function toggle(day) {
    const next = value.includes(day) ? value.filter((item) => item !== day) : [...value, day];
    onChange(WEEKDAYS.filter((item) => next.includes(item)));
  }

  return (
    <div className="sr-weekdays">
      {WEEKDAYS.map((day) => (
        <button
          key={day}
          type="button"
          className={value.includes(day) ? "is-on" : ""}
          onClick={() => toggle(day)}
          aria-pressed={value.includes(day)}
        >
          {day.charAt(0)}
          <span className="sr-sr-only">{humanize(day)}</span>
        </button>
      ))}
    </div>
  );
}

export function SearchBox({ value, onChange, placeholder }) {
  return (
    <label className="sr-search">
      <Icon name="search" size={16} />
      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
      />
    </label>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="sr-tabs" role="tablist">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={value === tab.id}
          className={value === tab.id ? "is-active" : ""}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
          {tab.count !== undefined && <em>{tab.count}</em>}
        </button>
      ))}
    </div>
  );
}

export function KpiCard({ label, value, detail, tone = "" }) {
  return (
    <article className={`sr-kpi ${tone ? `is-${tone}` : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      {detail && <p>{detail}</p>}
    </article>
  );
}

export function PageIntro({ title, detail, actions }) {
  return (
    <div className="sr-page-intro">
      <div>
        <h1>{title}</h1>
        {detail && <p>{detail}</p>}
      </div>
      {actions && <div className="sr-actions">{actions}</div>}
    </div>
  );
}

export function CheckField({ label, checked, onChange }) {
  return (
    <label className="sr-check">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

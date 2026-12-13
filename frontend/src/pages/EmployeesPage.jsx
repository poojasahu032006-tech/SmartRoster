
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import {
  ROLE_TITLES,
  WEEKLY_OFF_TYPES,
  SHIFT_TYPES,
} from "../constants";
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  Field,
  LoadingState,
  Modal,
  PageIntro,
  SelectInput,
  TextInput,
  CheckField,
  WeekdayField,
} from "../components/ui";
import { humanize } from "../utils/format";

const today = new Date().toISOString().slice(0, 10);

const blankForm = {
  employee_code: "",
  full_name: "",
  email: "",
  role_title: "EXEC",
  pod_id: "",
  weekly_off_type: "FIXED",
  fixed_weekly_offs: ["SUN"],
  required_weekly_offs_per_week: 1,
  preferred_weekly_offs: [],
  preferred_shift: "GENERAL",
  max_daily_workload: 1,
  preferred_max_brands_per_day: 2,
  is_rosterable: true,
  is_active: true,
  joined_on: today,
  relieved_on: "",
};

export default function EmployeesPage({ user }) {
  const canManage = ["ADMIN", "MANAGER"].includes(user?.role);

  const [employees, setEmployees] = useState([]);
  const [pods, setPods] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [search, setSearch] = useState("");
  const [podFilter, setPodFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ACTIVE");
  const [modal, setModal] = useState(null);
  const [form, setForm] = useState(blankForm);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [employeeRes, podRes] = await Promise.all([
        api.employees.list(),
        api.pods.list(),
      ]);

      setEmployees(employeeRes.data || []);
      setPods(podRes.data || []);
    } catch (err) {
      setError(err.message || "Unable to load employee records.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  function updateField(name, value) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  function openCreate() {
    if (!canManage) return;

    setForm({
      ...blankForm,
      pod_id: pods.length ? String(pods[0].id) : "",
    });
    setModal({ mode: "create" });
    setError("");
  }

  function openEdit(employee) {
    if (!canManage) return;

    setForm({
      employee_code: employee.employee_code || "",
      full_name: employee.full_name || "",
      email: employee.email || "",
      role_title: employee.role_title || "EXEC",
      pod_id: String(employee.pod_id || ""),
      weekly_off_type: employee.weekly_off_type || "FIXED",
      fixed_weekly_offs: employee.fixed_weekly_offs || [],
      required_weekly_offs_per_week:
        employee.required_weekly_offs_per_week ?? 1,
      preferred_weekly_offs: employee.preferred_weekly_offs || [],
      preferred_shift: employee.preferred_shift || "GENERAL",
      max_daily_workload: employee.max_daily_workload ?? 1,
      preferred_max_brands_per_day:
        employee.preferred_max_brands_per_day ?? 2,
      is_rosterable: employee.is_rosterable ?? true,
      is_active: employee.is_active ?? true,
      joined_on: employee.joined_on || today,
      relieved_on: employee.relieved_on || "",
    });

    setModal({ mode: "edit", employee });
    setError("");
  }

  function closeModal() {
    if (saving) return;
    setModal(null);
    setError("");
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!canManage) return;

    setError("");
    setSuccess("");

    if (!form.pod_id) {
      setError("Please select a pod for this employee.");
      return;
    }

    if (
      form.weekly_off_type === "FIXED" &&
      (!form.fixed_weekly_offs || !form.fixed_weekly_offs.length)
    ) {
      setError("Select at least one fixed weekly off.");
      return;
    }

    if (form.relieved_on && form.relieved_on < form.joined_on) {
      setError("Relieved date cannot be earlier than joining date.");
      return;
    }

    setSaving(true);

    const payload = {
      ...form,
      employee_code: form.employee_code.trim().toUpperCase(),
      full_name: form.full_name.trim(),
      email: form.email.trim(),
      pod_id: Number(form.pod_id),
      required_weekly_offs_per_week: Number(
        form.required_weekly_offs_per_week
      ),
      max_daily_workload: Number(form.max_daily_workload),
      preferred_max_brands_per_day: Number(
        form.preferred_max_brands_per_day
      ),
      fixed_weekly_offs:
        form.weekly_off_type === "FIXED"
          ? form.fixed_weekly_offs
          : [],
      preferred_weekly_offs: form.preferred_weekly_offs,
      relieved_on: form.relieved_on || null,
    };

    try {
      if (modal.mode === "create") {
        await api.employees.create(payload);
        setSuccess("Employee created successfully.");
      } else {
        await api.employees.update(modal.employee.id, payload);
        setSuccess("Employee updated successfully.");
      }

      setModal(null);
      await loadData();
    } catch (err) {
      setError(err.message || "Unable to save employee.");
    } finally {
      setSaving(false);
    }
  }

  const filteredEmployees = employees.filter((employee) => {
    const query = search.trim().toLowerCase();

    const matchesSearch =
      !query ||
      employee.full_name?.toLowerCase().includes(query) ||
      employee.employee_code?.toLowerCase().includes(query) ||
      employee.email?.toLowerCase().includes(query);

    const matchesPod =
      podFilter === "ALL" || String(employee.pod_id) === podFilter;

    const matchesStatus =
      statusFilter === "ALL" ||
      (statusFilter === "ACTIVE" && employee.is_active) ||
      (statusFilter === "INACTIVE" && !employee.is_active);

    return matchesSearch && matchesPod && matchesStatus;
  });

  const activeCount = employees.filter((item) => item.is_active).length;
  const rosterableCount = employees.filter(
    (item) => item.is_active && item.is_rosterable
  ).length;

  if (loading) {
    return <LoadingState label="Loading employee directory..." />;
  }

  return (
    <>
      <PageIntro
        title="Employee Management"
        detail="Maintain employee profiles, pod membership, shift preferences and weekly-off rules."
        actions={
          canManage ? (
            <Button variant="primary" onClick={openCreate}>
              + Add employee
            </Button>
          ) : null
        }
      />

      {error && !modal && <Alert tone="danger">{error}</Alert>}
      {success && (
        <Alert tone="success" onClose={() => setSuccess("")}>
          {success}
        </Alert>
      )}

      <div className="sr-kpi-grid">
        <div className="sr-kpi">
          <span>Total employees</span>
          <strong>{employees.length}</strong>
          <p>Employee directory</p>
        </div>
        <div className="sr-kpi">
          <span>Active employees</span>
          <strong>{activeCount}</strong>
          <p>Currently active records</p>
        </div>
        <div className="sr-kpi">
          <span>Rosterable employees</span>
          <strong>{rosterableCount}</strong>
          <p>Eligible for roster generation</p>
        </div>
        <div className="sr-kpi">
          <span>Pods</span>
          <strong>{pods.length}</strong>
          <p>Configured operational teams</p>
        </div>
      </div>

      <section className="sr-card">
        <div className="sr-card-head">
          <div>
            <h2>Employee directory</h2>
            <p>Search and update employee information.</p>
          </div>
        </div>

        <div className="sr-filter-row">
          <Field label="Search employees">
            <TextInput
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Name, employee code or email"
            />
          </Field>

          <Field label="Filter by pod">
            <SelectInput
              value={podFilter}
              onChange={(event) => setPodFilter(event.target.value)}
            >
              <option value="ALL">All pods</option>
              {pods.map((pod) => (
                <option key={pod.id} value={pod.id}>{pod.name}</option>
              ))}
            </SelectInput>
          </Field>

          <Field label="Employee status">
            <SelectInput
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
              <option value="ALL">All employees</option>
            </SelectInput>
          </Field>
        </div>

        <div className="sr-table-wrap">
          <table className="sr-table">
            <thead>
              <tr>
                <th>Employee</th>
                <th>Role</th>
                <th>Pod</th>
                <th>Weekly off</th>
                <th>Preferred shift</th>
                <th>Roster status</th>
                {canManage && <th>Action</th>}
              </tr>
            </thead>
            <tbody>
              {filteredEmployees.map((employee) => (
                <tr key={employee.id}>
                  <td>
                    <strong>{employee.full_name}</strong>
                    <div className="sr-muted">{employee.employee_code}</div>
                    <div className="sr-muted">{employee.email}</div>
                  </td>
                  <td>{humanize(employee.role_title)}</td>
                  <td>{employee.pod_name || "—"}</td>
                  <td>
                    {humanize(employee.weekly_off_type)}
                    {employee.weekly_off_type === "FIXED" &&
                      employee.fixed_weekly_offs?.length > 0 && (
                        <div className="sr-muted">
                          {employee.fixed_weekly_offs.join(", ")}
                        </div>
                      )}
                  </td>
                  <td>{humanize(employee.preferred_shift)}</td>
                  <td>
                    <div className="sr-actions">
                      <Badge tone={employee.is_active ? "success" : "neutral"}>
                        {employee.is_active ? "Active" : "Inactive"}
                      </Badge>
                      <Badge tone={employee.is_rosterable ? "info" : "warning"}>
                        {employee.is_rosterable ? "Rosterable" : "Excluded"}
                      </Badge>
                    </div>
                  </td>
                  {canManage && (
                    <td>
                      <Button onClick={() => openEdit(employee)}>Edit</Button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>

          {!filteredEmployees.length && (
            <EmptyState
              title="No employees found"
              detail="Try changing the search or filters, or add a new employee."
            />
          )}
        </div>
      </section>

      {modal && canManage && (
        <Modal
          title={modal.mode === "create" ? "Add employee" : "Edit employee"}
          onClose={closeModal}
          wide
          footer={
            <>
              <Button onClick={closeModal} disabled={saving}>Cancel</Button>
              <Button
                variant="primary"
                type="submit"
                form="employee-form"
                busy={saving}
              >
                Save employee
              </Button>
            </>
          }
        >
          {error && <Alert tone="danger">{error}</Alert>}

          <form id="employee-form" onSubmit={handleSubmit}>
            <div className="sr-form-grid">
              <Field label="Employee code">
                <TextInput
                  value={form.employee_code}
                  onChange={(event) => updateField("employee_code", event.target.value)}
                  maxLength={20}
                  required
                />
              </Field>

              <Field label="Full name">
                <TextInput
                  value={form.full_name}
                  onChange={(event) => updateField("full_name", event.target.value)}
                  maxLength={120}
                  required
                />
              </Field>

              <Field label="Email">
                <TextInput
                  type="email"
                  value={form.email}
                  onChange={(event) => updateField("email", event.target.value)}
                  maxLength={150}
                  required
                />
              </Field>

              <Field label="Role">
                <SelectInput
                  value={form.role_title}
                  onChange={(event) => updateField("role_title", event.target.value)}
                >
                  {ROLE_TITLES.map((role) => (
                    <option key={role} value={role}>{humanize(role)}</option>
                  ))}
                </SelectInput>
              </Field>

              <Field label="Pod">
                <SelectInput
                  value={form.pod_id}
                  onChange={(event) => updateField("pod_id", event.target.value)}
                  required
                >
                  <option value="">Select pod</option>
                  {pods.map((pod) => (
                    <option key={pod.id} value={pod.id}>{pod.name}</option>
                  ))}
                </SelectInput>
              </Field>

              <Field label="Preferred shift">
                <SelectInput
                  value={form.preferred_shift}
                  onChange={(event) => updateField("preferred_shift", event.target.value)}
                >
                  {SHIFT_TYPES.map((shift) => (
                    <option key={shift} value={shift}>{humanize(shift)}</option>
                  ))}
                </SelectInput>
              </Field>

              <Field label="Weekly-off type">
                <SelectInput
                  value={form.weekly_off_type}
                  onChange={(event) => updateField("weekly_off_type", event.target.value)}
                >
                  {WEEKLY_OFF_TYPES.map((item) => (
                    <option key={item} value={item}>{humanize(item)}</option>
                  ))}
                </SelectInput>
              </Field>

              <Field label="Required weekly offs per week">
                <TextInput
                  type="number"
                  min="1"
                  max="3"
                  value={form.required_weekly_offs_per_week}
                  onChange={(event) => updateField("required_weekly_offs_per_week", event.target.value)}
                  required
                />
              </Field>

              {form.weekly_off_type === "FIXED" && (
                <Field label="Fixed weekly off days">
                  <WeekdayField
                    value={form.fixed_weekly_offs}
                    onChange={(value) => updateField("fixed_weekly_offs", value)}
                  />
                </Field>
              )}

              <Field label="Preferred weekly off days">
                <WeekdayField
                  value={form.preferred_weekly_offs}
                  onChange={(value) => updateField("preferred_weekly_offs", value)}
                />
              </Field>

              <Field label="Maximum daily workload">
                <TextInput
                  type="number"
                  min="0.01"
                  max="1.5"
                  step="0.05"
                  value={form.max_daily_workload}
                  onChange={(event) => updateField("max_daily_workload", event.target.value)}
                  required
                />
              </Field>

              <Field label="Preferred maximum brands per day">
                <TextInput
                  type="number"
                  min="1"
                  step="1"
                  value={form.preferred_max_brands_per_day}
                  onChange={(event) => updateField("preferred_max_brands_per_day", event.target.value)}
                  required
                />
              </Field>

              <Field label="Joining date">
                <TextInput
                  type="date"
                  value={form.joined_on}
                  onChange={(event) => updateField("joined_on", event.target.value)}
                  required
                />
              </Field>

              <Field label="Relieved date (optional)">
                <TextInput
                  type="date"
                  value={form.relieved_on}
                  onChange={(event) => updateField("relieved_on", event.target.value)}
                  min={form.joined_on}
                />
              </Field>
            </div>

            <div className="sr-form-grid">
              <CheckField
                label="Active employee"
                checked={form.is_active}
                onChange={(value) => updateField("is_active", value)}
              />
              <CheckField
                label="Eligible for roster generation"
                checked={form.is_rosterable}
                onChange={(value) => updateField("is_rosterable", value)}
              />
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}

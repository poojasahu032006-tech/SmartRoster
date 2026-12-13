
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { TIME_OFF_TYPES, TIME_OFF_STATUSES } from "../constants";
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
  Tabs,
  TextInput,
  TextArea,
} from "../components/ui";
import { humanize } from "../utils/format";

const today = new Date().toISOString().slice(0, 10);

const blankHoliday = {
  name: "",
  holiday_date: today,
  region: "IN",
};

const blankTimeOff = {
  employee_id: "",
  off_type: "PLANNED_LEAVE",
  status: "APPROVED",
  start_date: today,
  end_date: today,
  reason: "",
};

export default function CalendarPage({ user }) {
  const isAdmin = user?.role === "ADMIN";
  const canManageTimeOff = ["ADMIN", "MANAGER"].includes(user?.role);

  const [holidays, setHolidays] = useState([]);
  const [timeOff, setTimeOff] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [tab, setTab] = useState("holidays");
  const [modal, setModal] = useState(null);
  const [holidayForm, setHolidayForm] = useState(blankHoliday);
  const [timeOffForm, setTimeOffForm] = useState(blankTimeOff);
  const [statusFilter, setStatusFilter] = useState("ALL");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [holidayRes, timeOffRes, employeeRes] = await Promise.all([
        api.calendar.holidays({}),
        api.calendar.timeOff({}),
        api.employees.list(),
      ]);
      setHolidays(holidayRes.data || []);
      setTimeOff(timeOffRes.data || []);
      setEmployees(employeeRes.data || []);
    } catch (err) {
      setError(err.message || "Unable to load calendar data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  function openHolidayCreate() {
    if (!isAdmin) return;
    setHolidayForm(blankHoliday);
    setModal({ type: "holiday", mode: "create" });
    setError("");
  }

  function openHolidayEdit(item) {
    if (!isAdmin) return;
    setHolidayForm({
      name: item.name || "",
      holiday_date: item.holiday_date || today,
      region: item.region || "IN",
    });
    setModal({ type: "holiday", mode: "edit", item });
    setError("");
  }

  function openTimeOffCreate() {
    if (!canManageTimeOff) return;
    setTimeOffForm(blankTimeOff);
    setModal({ type: "timeoff", mode: "create" });
    setError("");
  }

  function openTimeOffEdit(item) {
    if (!canManageTimeOff) return;
    setTimeOffForm({
      employee_id: String(item.employee_id),
      off_type: item.off_type || "PLANNED_LEAVE",
      status: item.status || "APPROVED",
      start_date: item.start_date || today,
      end_date: item.end_date || today,
      reason: item.reason || "",
    });
    setModal({ type: "timeoff", mode: "edit", item });
    setError("");
  }

  function closeModal() {
    if (saving) return;
    setModal(null);
    setError("");
  }

  async function handleSubmit(event) {
    event.preventDefault();

    if (
      !modal ||
      (modal.type === "holiday" && !isAdmin) ||
      (modal.type === "timeoff" && !canManageTimeOff)
    ) {
      return;
    }

    setError("");
    setSuccess("");
    setSaving(true);

    try {
      if (modal.type === "holiday") {
        const payload = {
          ...holidayForm,
          name: holidayForm.name.trim(),
          region: holidayForm.region.trim().toUpperCase(),
        };

        if (modal.mode === "create") {
          await api.calendar.createHoliday(payload);
          setSuccess("Holiday added successfully.");
        } else {
          await api.calendar.updateHoliday(modal.item.id, payload);
          setSuccess("Holiday updated successfully.");
        }
      } else {
        const payload = {
          ...timeOffForm,
          employee_id: Number(timeOffForm.employee_id),
        };

        if (modal.mode === "create") {
          await api.calendar.createTimeOff(payload);
          setSuccess("Employee availability record added.");
        } else {
          await api.calendar.updateTimeOff(modal.item.id, payload);
          setSuccess("Employee availability record updated.");
        }
      }

      setModal(null);
      await loadData();
    } catch (err) {
      setError(err.message || "Unable to save calendar record.");
    } finally {
      setSaving(false);
    }
  }

  async function deleteRecord(type, item) {
    if (type === "holiday" && !isAdmin) return;
    if (type === "timeoff" && !canManageTimeOff) return;

    const label = type === "holiday" ? item.name : item.employee_name;
    if (!window.confirm(`Delete this record for ${label}?`)) return;

    setError("");
    setSuccess("");

    try {
      if (type === "holiday") {
        await api.calendar.deleteHoliday(item.id);
        setSuccess("Holiday deleted.");
      } else {
        await api.calendar.deleteTimeOff(item.id);
        setSuccess("Availability record deleted.");
      }
      await loadData();
    } catch (err) {
      setError(err.message || "Unable to delete record.");
    }
  }

  const filteredTimeOff = timeOff.filter(
    (item) => statusFilter === "ALL" || item.status === statusFilter
  );

  const pendingCount = timeOff.filter((item) => item.status === "PENDING").length;
  const approvedCount = timeOff.filter((item) => item.status === "APPROVED").length;

  if (loading) return <LoadingState label="Loading calendar and availability..." />;

  const canAdd = tab === "holidays" ? isAdmin : canManageTimeOff;

  return (
    <>
      <PageIntro
        title="Calendar & Availability"
        detail="Manage regional public holidays, planned leave, compensatory offs and employee unavailability."
        actions={
          canAdd ? (
            <Button
              variant="primary"
              onClick={tab === "holidays" ? openHolidayCreate : openTimeOffCreate}
            >
              + {tab === "holidays" ? "Add holiday" : "Add leave"}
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
          <span>Public holidays</span>
          <strong>{holidays.length}</strong>
          <p>Configured calendar dates</p>
        </div>
        <div className="sr-kpi">
          <span>Availability records</span>
          <strong>{timeOff.length}</strong>
          <p>Employee leave and unavailability</p>
        </div>
        <div className="sr-kpi">
          <span>Approved</span>
          <strong>{approvedCount}</strong>
          <p>Approved availability records</p>
        </div>
        <div className="sr-kpi">
          <span>Pending</span>
          <strong>{pendingCount}</strong>
          <p>Awaiting approval</p>
        </div>
      </div>

      <section className="sr-card">
        <div className="sr-card-head">
          <div>
            <h2>Calendar records</h2>
            <p>Maintain holidays and employee availability.</p>
          </div>
        </div>

        <Tabs
          tabs={[
            { id: "holidays", label: "Public holidays", count: holidays.length },
            { id: "timeoff", label: "Employee leave", count: timeOff.length },
          ]}
          value={tab}
          onChange={setTab}
        />

        {tab === "holidays" && (
          <div className="sr-table-wrap">
            <table className="sr-table">
              <thead>
                <tr>
                  <th>Holiday</th>
                  <th>Date</th>
                  <th>Region</th>
                  {isAdmin && <th>Action</th>}
                </tr>
              </thead>
              <tbody>
                {holidays.map((item) => (
                  <tr key={item.id}>
                    <td><strong>{item.name}</strong></td>
                    <td>{item.holiday_date}</td>
                    <td>{item.region}</td>
                    {isAdmin && (
                      <td>
                        <div className="sr-actions">
                          <Button onClick={() => openHolidayEdit(item)}>Edit</Button>
                          <Button
                            variant="danger"
                            onClick={() => deleteRecord("holiday", item)}
                          >
                            Delete
                          </Button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
            {!holidays.length && (
              <EmptyState
                title="No public holidays"
                detail="Add a regional holiday to your scheduling calendar."
              />
            )}
          </div>
        )}

        {tab === "timeoff" && (
          <>
            <div className="sr-filter-row">
              <Field label="Filter by approval status">
                <SelectInput
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value)}
                >
                  <option value="ALL">All statuses</option>
                  {TIME_OFF_STATUSES.map((status) => (
                    <option key={status} value={status}>{humanize(status)}</option>
                  ))}
                </SelectInput>
              </Field>
            </div>

            <div className="sr-table-wrap">
              <table className="sr-table">
                <thead>
                  <tr>
                    <th>Employee</th>
                    <th>Type</th>
                    <th>Start date</th>
                    <th>End date</th>
                    <th>Status</th>
                    <th>Reason</th>
                    {canManageTimeOff && <th>Action</th>}
                  </tr>
                </thead>
                <tbody>
                  {filteredTimeOff.map((item) => (
                    <tr key={item.id}>
                      <td><strong>{item.employee_name}</strong></td>
                      <td>{humanize(item.off_type)}</td>
                      <td>{item.start_date}</td>
                      <td>{item.end_date}</td>
                      <td>
                        <Badge
                          tone={
                            item.status === "APPROVED"
                              ? "success"
                              : item.status === "PENDING"
                                ? "warning"
                                : "neutral"
                          }
                        >
                          {humanize(item.status)}
                        </Badge>
                      </td>
                      <td>{item.reason || "—"}</td>
                      {canManageTimeOff && (
                        <td>
                          <div className="sr-actions">
                            <Button onClick={() => openTimeOffEdit(item)}>Edit</Button>
                            <Button
                              variant="danger"
                              onClick={() => deleteRecord("timeoff", item)}
                            >
                              Delete
                            </Button>
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {!filteredTimeOff.length && (
                <EmptyState
                  title="No leave records found"
                  detail="Try another status filter or add an employee leave record."
                />
              )}
            </div>
          </>
        )}
      </section>

      {modal && (
        <Modal
          title={
            modal.type === "holiday"
              ? modal.mode === "create" ? "Add public holiday" : "Edit public holiday"
              : modal.mode === "create" ? "Add employee leave" : "Edit employee leave"
          }
          onClose={closeModal}
          footer={
            <>
              <Button onClick={closeModal} disabled={saving}>Cancel</Button>
              <Button
                variant="primary"
                type="submit"
                form="calendar-form"
                busy={saving}
              >
                Save record
              </Button>
            </>
          }
        >
          {error && <Alert tone="danger">{error}</Alert>}

          <form id="calendar-form" onSubmit={handleSubmit}>
            {modal.type === "holiday" ? (
              <>
                <Field label="Holiday name">
                  <TextInput
                    value={holidayForm.name}
                    onChange={(event) =>
                      setHolidayForm((current) => ({ ...current, name: event.target.value }))
                    }
                    maxLength={120}
                    required
                  />
                </Field>
                <Field label="Holiday date">
                  <TextInput
                    type="date"
                    value={holidayForm.holiday_date}
                    onChange={(event) =>
                      setHolidayForm((current) => ({ ...current, holiday_date: event.target.value }))
                    }
                    required
                  />
                </Field>
                <Field label="Region">
                  <TextInput
                    value={holidayForm.region}
                    onChange={(event) =>
                      setHolidayForm((current) => ({
                        ...current,
                        region: event.target.value.toUpperCase(),
                      }))
                    }
                    maxLength={20}
                    required
                  />
                </Field>
              </>
            ) : (
              <>
                <Field label="Employee">
                  <SelectInput
                    value={timeOffForm.employee_id}
                    onChange={(event) =>
                      setTimeOffForm((current) => ({ ...current, employee_id: event.target.value }))
                    }
                    required
                  >
                    <option value="">Select employee</option>
                    {employees.map((employee) => (
                      <option key={employee.id} value={employee.id}>
                        {employee.full_name} ({employee.employee_code})
                      </option>
                    ))}
                  </SelectInput>
                </Field>

                <Field label="Leave type">
                  <SelectInput
                    value={timeOffForm.off_type}
                    onChange={(event) =>
                      setTimeOffForm((current) => ({ ...current, off_type: event.target.value }))
                    }
                  >
                    {TIME_OFF_TYPES.map((type) => (
                      <option key={type} value={type}>{humanize(type)}</option>
                    ))}
                  </SelectInput>
                </Field>

                <Field label="Approval status">
                  <SelectInput
                    value={timeOffForm.status}
                    onChange={(event) =>
                      setTimeOffForm((current) => ({ ...current, status: event.target.value }))
                    }
                  >
                    {TIME_OFF_STATUSES.map((status) => (
                      <option key={status} value={status}>{humanize(status)}</option>
                    ))}
                  </SelectInput>
                </Field>

                <Field label="Start date">
                  <TextInput
                    type="date"
                    value={timeOffForm.start_date}
                    onChange={(event) =>
                      setTimeOffForm((current) => ({ ...current, start_date: event.target.value }))
                    }
                    required
                  />
                </Field>

                <Field label="End date">
                  <TextInput
                    type="date"
                    value={timeOffForm.end_date}
                    onChange={(event) =>
                      setTimeOffForm((current) => ({ ...current, end_date: event.target.value }))
                    }
                    min={timeOffForm.start_date}
                    required
                  />
                </Field>

                <Field label="Reason (optional)">
                  <TextArea
                    value={timeOffForm.reason}
                    onChange={(event) =>
                      setTimeOffForm((current) => ({ ...current, reason: event.target.value }))
                    }
                    rows={3}
                    placeholder="Add a short reason..."
                  />
                </Field>
              </>
            )}
          </form>
        </Modal>
      )}
    </>
  );
}

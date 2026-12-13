
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import {
  RESOURCE_MODELS,
  OPERATING_RULES,
  PROCESS_SHIFT_TYPES,
  ASSIGNMENT_ROLES,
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
  Tabs,
  TextInput,
  WeekdayField,
  CheckField,
} from "../components/ui";
import { humanize } from "../utils/format";

const blankBrand = {
  brand_code: "",
  name: "",
  pod_id: "",
  resource_model: "SINGLE_RESOURCE",
  holiday_region: "IN",
  is_active: true,
};

const blankProcess = {
  brand_id: "",
  process_name: "",
  operating_rule: "365_DAYS",
  custom_operating_days: [],
  observe_public_holidays: true,
  shift_type: "GENERAL",
  shift_start_time: "09:00",
  shift_end_time: "18:00",
  min_staff_weekday: 1,
  min_staff_weekend: 1,
  min_staff_holiday: 1,
  is_active: true,
};

const blankAssignment = {
  employee_id: "",
  brand_process_id: "",
  assignment_role: "PRIMARY",
  workload_weight: 1,
  priority_rank: 1,
  is_active: true,
};

function BrandForm({ value, onChange, pods }) {
  return (
    <div className="sr-form-grid">
      <Field label="Brand code">
        <TextInput
          value={value.brand_code}
          onChange={(e) => onChange("brand_code", e.target.value)}
          maxLength={16}
          required
        />
      </Field>
      <Field label="Brand name">
        <TextInput
          value={value.name}
          onChange={(e) => onChange("name", e.target.value)}
          maxLength={100}
          required
        />
      </Field>
      <Field label="Pod">
        <SelectInput
          value={value.pod_id}
          onChange={(e) => onChange("pod_id", e.target.value)}
          required
        >
          <option value="">Select pod</option>
          {pods.map((pod) => (
            <option key={pod.id} value={pod.id}>{pod.name}</option>
          ))}
        </SelectInput>
      </Field>
      <Field label="Resource model">
        <SelectInput
          value={value.resource_model}
          onChange={(e) => onChange("resource_model", e.target.value)}
        >
          {RESOURCE_MODELS.map((item) => (
            <option key={item} value={item}>{humanize(item)}</option>
          ))}
        </SelectInput>
      </Field>
      <Field label="Holiday region">
        <TextInput
          value={value.holiday_region}
          onChange={(e) => onChange("holiday_region", e.target.value.toUpperCase())}
          maxLength={20}
          required
        />
      </Field>
      <Field label="Brand status">
        <CheckField
          label="Brand is active"
          checked={value.is_active}
          onChange={(checked) => onChange("is_active", checked)}
        />
      </Field>
    </div>
  );
}

export default function BrandsPage({ user }) {
  const isAdmin = user?.role === "ADMIN";
  const canManageAssignments = isAdmin || user?.role === "MANAGER";

  const [brands, setBrands] = useState([]);
  const [pods, setPods] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [processes, setProcesses] = useState([]);
  const [assignments, setAssignments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [tab, setTab] = useState("brands");
  const [selectedBrand, setSelectedBrand] = useState("");
  const [modal, setModal] = useState(null);
  const [brandForm, setBrandForm] = useState(blankBrand);
  const [processForm, setProcessForm] = useState(blankProcess);
  const [assignmentForm, setAssignmentForm] = useState(blankAssignment);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [brandRes, podRes, employeeRes, assignmentRes] = await Promise.all([
        api.brands.list(),
        api.pods.list(),
        api.employees.list(),
        api.brands.assignments({}),
      ]);

      const brandList = brandRes.data || [];

      setBrands(brandList);
      setPods(podRes.data || []);
      setEmployees(employeeRes.data || []);
      setAssignments(assignmentRes.data || []);

      const processResults = await Promise.all(
        brandList.map((brand) => api.brands.processes(brand.id))
      );

      const allProcesses = processResults.flatMap(
        (result) => result.data || []
      );

      setProcesses(allProcesses);

      setSelectedBrand((current) => {
        if (
          current &&
          brandList.some((brand) => String(brand.id) === String(current))
        ) {
          return current;
        }

        return brandList.length ? String(brandList[0].id) : "";
      });
    } catch (err) {
      setError(err.message || "Unable to load brand configuration.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const selectedBrandProcesses = useMemo(
    () =>
      processes.filter(
        (process) => String(process.brand_id) === String(selectedBrand)
      ),
    [processes, selectedBrand]
  );

  function updateBrandField(name, value) {
    setBrandForm((current) => ({ ...current, [name]: value }));
  }

  function updateProcessField(name, value) {
    setProcessForm((current) => ({ ...current, [name]: value }));
  }

  function updateAssignmentField(name, value) {
    setAssignmentForm((current) => ({ ...current, [name]: value }));
  }

  function openCreateBrand() {
    if (!isAdmin) return;
    setBrandForm(blankBrand);
    setModal({ type: "brand", mode: "create" });
    setError("");
  }

  function openEditBrand(brand) {
    if (!isAdmin) return;

    setBrandForm({
      brand_code: brand.brand_code || "",
      name: brand.name || "",
      pod_id: String(brand.pod_id || ""),
      resource_model: brand.resource_model || "SINGLE_RESOURCE",
      holiday_region: brand.holiday_region || "IN",
      is_active: brand.is_active,
    });

    setModal({ type: "brand", mode: "edit", item: brand });
    setError("");
  }

  function openCreateProcess() {
    if (!isAdmin) return;

    setProcessForm({ ...blankProcess, brand_id: selectedBrand });
    setModal({ type: "process", mode: "create" });
    setError("");
  }

  function openEditProcess(process) {
    if (!isAdmin) return;

    setProcessForm({
      brand_id: String(process.brand_id),
      process_name: process.process_name || "",
      operating_rule: process.operating_rule || "365_DAYS",
      custom_operating_days: process.custom_operating_days || [],
      observe_public_holidays: process.observe_public_holidays,
      shift_type: process.shift_type || "GENERAL",
      shift_start_time: process.shift_start_time || "09:00",
      shift_end_time: process.shift_end_time || "18:00",
      min_staff_weekday: process.min_staff_weekday ?? 1,
      min_staff_weekend: process.min_staff_weekend ?? 1,
      min_staff_holiday: process.min_staff_holiday ?? 1,
      is_active: process.is_active,
    });

    setModal({ type: "process", mode: "edit", item: process });
    setError("");
  }

  function openCreateAssignment() {
    if (!canManageAssignments) return;

    setAssignmentForm({
      ...blankAssignment,
      brand_process_id: selectedBrandProcesses.length
        ? String(selectedBrandProcesses[0].id)
        : "",
    });

    setModal({ type: "assignment", mode: "create" });
    setError("");
  }

  function closeModal() {
    if (saving) return;
    setModal(null);
    setError("");
  }

  async function handleSubmit(event) {
    event.preventDefault();

    if (!modal) return;
    if (modal.type === "brand" && !isAdmin) return;
    if (modal.type === "process" && !isAdmin) return;
    if (modal.type === "assignment" && !canManageAssignments) return;

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      if (modal.type === "brand") {
        const payload = {
          ...brandForm,
          pod_id: Number(brandForm.pod_id),
        };

        if (modal.mode === "create") {
          await api.brands.create(payload);
          setSuccess("Brand created successfully.");
        } else {
          await api.brands.update(modal.item.id, payload);
          setSuccess("Brand updated successfully.");
        }
      }

      if (modal.type === "process") {
        const payload = {
          ...processForm,
          brand_id: Number(processForm.brand_id),
          min_staff_weekday: Number(processForm.min_staff_weekday),
          min_staff_weekend: Number(processForm.min_staff_weekend),
          min_staff_holiday: Number(processForm.min_staff_holiday),
          custom_operating_days:
            processForm.operating_rule === "CUSTOM_DAYS"
              ? processForm.custom_operating_days
              : null,
        };

        if (modal.mode === "create") {
          await api.brands.createProcess(payload.brand_id, payload);
          setSuccess("Process created successfully.");
        } else {
          await api.brands.updateProcess(modal.item.id, payload);
          setSuccess("Process updated successfully.");
        }
      }

      if (modal.type === "assignment") {
        const payload = {
          ...assignmentForm,
          employee_id: Number(assignmentForm.employee_id),
          brand_process_id: Number(assignmentForm.brand_process_id),
          workload_weight: Number(assignmentForm.workload_weight),
          priority_rank: Number(assignmentForm.priority_rank),
        };

        await api.brands.createAssignment(payload);
        setSuccess("Employee assignment created successfully.");
      }

      setModal(null);
      await loadData();
    } catch (err) {
      setError(err.message || "Unable to save changes.");
    } finally {
      setSaving(false);
    }
  }

  async function removeAssignment(assignment) {
    if (!canManageAssignments) return;

    if (
      !window.confirm(
        `Remove ${assignment.employee_name}'s assignment to ${assignment.process_name}?`
      )
    ) {
      return;
    }

    setError("");
    setSuccess("");

    try {
      await api.brands.deleteAssignment(assignment.id);
      setSuccess("Assignment removed.");
      await loadData();
    } catch (err) {
      setError(err.message || "Could not remove assignment.");
    }
  }

  if (loading) {
    return <LoadingState label="Loading brands and processes..." />;
  }

  return (
    <>
      <PageIntro
        title="Brands & Processes"
        detail="Configure brand ownership, process operating rules, staffing requirements and employee assignments."
        actions={
          (tab === "brands" && isAdmin) ||
          (tab === "processes" && isAdmin) ||
          (tab === "assignments" && canManageAssignments) ? (
            <Button
              variant="primary"
              onClick={
                tab === "brands"
                  ? openCreateBrand
                  : tab === "processes"
                    ? openCreateProcess
                    : openCreateAssignment
              }
            >
              + {tab === "brands"
                ? "Add brand"
                : tab === "processes"
                  ? "Add process"
                  : "Add assignment"}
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
          <span>Total brands</span>
          <strong>{brands.length}</strong>
          <p>{brands.filter((brand) => brand.is_active).length} active</p>
        </div>

        <div className="sr-kpi">
          <span>Processes</span>
          <strong>{processes.length}</strong>
          <p>Configured operating processes</p>
        </div>

        <div className="sr-kpi">
          <span>Assignments</span>
          <strong>{assignments.length}</strong>
          <p>{assignments.filter((item) => item.is_active).length} active</p>
        </div>

        <div className="sr-kpi">
          <span>Employees</span>
          <strong>{employees.length}</strong>
          <p>Available workforce records</p>
        </div>
      </div>

      <section className="sr-card">
        <div className="sr-card-head">
          <div>
            <h2>Configuration</h2>
            <p>Manage brands, operating processes and ownership.</p>
          </div>
        </div>

        <Tabs
          tabs={[
            { id: "brands", label: "Brands", count: brands.length },
            { id: "processes", label: "Processes", count: processes.length },
            { id: "assignments", label: "Assignments", count: assignments.length },
          ]}
          value={tab}
          onChange={setTab}
        />

        {tab === "brands" && (
          <div className="sr-table-wrap">
            <table className="sr-table">
              <thead>
                <tr>
                  <th>Brand</th>
                  <th>Pod</th>
                  <th>Resource model</th>
                  <th>Processes</th>
                  <th>Region</th>
                  <th>Status</th>
                  {isAdmin && <th>Action</th>}
                </tr>
              </thead>

              <tbody>
                {brands.map((brand) => (
                  <tr key={brand.id}>
                    <td>
                      <strong>{brand.name}</strong>
                      <div className="sr-muted">{brand.brand_code}</div>
                    </td>
                    <td>{brand.pod_name || "—"}</td>
                    <td>{humanize(brand.resource_model)}</td>
                    <td>{brand.process_count ?? 0}</td>
                    <td>{brand.holiday_region}</td>
                    <td>
                      <Badge tone={brand.is_active ? "success" : "neutral"}>
                        {brand.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </td>

                    {isAdmin && (
                      <td>
                        <Button onClick={() => openEditBrand(brand)}>
                          Edit
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>

            {!brands.length && (
              <EmptyState
                title="No brands configured"
                detail="Add a brand to begin configuring its processes."
              />
            )}
          </div>
        )}

        {tab === "processes" && (
          <>
            <div className="sr-filter-row">
              <Field label="Select brand">
                <SelectInput
                  value={selectedBrand}
                  onChange={(event) => setSelectedBrand(event.target.value)}
                >
                  <option value="">Select brand</option>
                  {brands.map((brand) => (
                    <option key={brand.id} value={brand.id}>
                      {brand.name}
                    </option>
                  ))}
                </SelectInput>
              </Field>
            </div>

            <div className="sr-table-wrap">
              <table className="sr-table">
                <thead>
                  <tr>
                    <th>Process</th>
                    <th>Operating rule</th>
                    <th>Shift</th>
                    <th>Weekday staff</th>
                    <th>Weekend staff</th>
                    <th>Holiday staff</th>
                    <th>Status</th>
                    {isAdmin && <th>Action</th>}
                  </tr>
                </thead>

                <tbody>
                  {selectedBrandProcesses.map((process) => (
                    <tr key={process.id}>
                      <td>
                        <strong>{process.process_name}</strong>
                      </td>
                      <td>{humanize(process.operating_rule)}</td>
                      <td>
                        {humanize(process.shift_type)}
                        <div className="sr-muted">
                          {process.shift_start_time}–{process.shift_end_time}
                        </div>
                      </td>
                      <td>{process.min_staff_weekday}</td>
                      <td>{process.min_staff_weekend}</td>
                      <td>{process.min_staff_holiday}</td>
                      <td>
                        <Badge tone={process.is_active ? "success" : "neutral"}>
                          {process.is_active ? "Active" : "Inactive"}
                        </Badge>
                      </td>

                      {isAdmin && (
                        <td>
                          <Button onClick={() => openEditProcess(process)}>
                            Edit
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>

              {!selectedBrandProcesses.length && (
                <EmptyState
                  title="No processes found"
                  detail={
                    selectedBrand
                      ? "Add a process for this brand."
                      : "Select a brand to view its processes."
                  }
                />
              )}
            </div>
          </>
        )}

        {tab === "assignments" && (
          <div className="sr-table-wrap">
            <table className="sr-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Brand</th>
                  <th>Process</th>
                  <th>Role</th>
                  <th>Workload</th>
                  <th>Priority</th>
                  <th>Status</th>
                  {canManageAssignments && <th>Action</th>}
                </tr>
              </thead>

              <tbody>
                {assignments.map((assignment) => (
                  <tr key={assignment.id}>
                    <td>{assignment.employee_name}</td>
                    <td>{assignment.brand_name}</td>
                    <td>{assignment.process_name}</td>
                    <td>{humanize(assignment.assignment_role)}</td>
                    <td>{assignment.workload_weight}</td>
                    <td>{assignment.priority_rank}</td>
                    <td>
                      <Badge tone={assignment.is_active ? "success" : "neutral"}>
                        {assignment.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </td>

                    {canManageAssignments && (
                      <td>
                        <Button
                          variant="danger"
                          onClick={() => removeAssignment(assignment)}
                        >
                          Remove
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>

            {!assignments.length && (
              <EmptyState
                title="No assignments found"
                detail="Create an employee-to-process assignment."
              />
            )}
          </div>
        )}
      </section>

      {modal && (
        <Modal
          title={
            modal.type === "brand"
              ? modal.mode === "create" ? "Add brand" : "Edit brand"
              : modal.type === "process"
                ? modal.mode === "create" ? "Add process" : "Edit process"
                : "Add employee assignment"
          }
          onClose={closeModal}
          wide
          footer={
            <>
              <Button onClick={closeModal} disabled={saving}>
                Cancel
              </Button>
              <Button
                variant="primary"
                type="submit"
                form="configuration-form"
                busy={saving}
              >
                Save changes
              </Button>
            </>
          }
        >
          {error && <Alert tone="danger">{error}</Alert>}

          <form id="configuration-form" onSubmit={handleSubmit}>
            {modal.type === "brand" && (
              <BrandForm
                value={brandForm}
                onChange={updateBrandField}
                pods={pods}
              />
            )}

            {modal.type === "process" && (
              <div className="sr-form-grid">
                <Field label="Brand">
                  <SelectInput
                    value={processForm.brand_id}
                    onChange={(e) =>
                      updateProcessField("brand_id", e.target.value)
                    }
                    required
                    disabled={modal.mode === "edit"}
                  >
                    <option value="">Select brand</option>
                    {brands.map((brand) => (
                      <option key={brand.id} value={brand.id}>
                        {brand.name}
                      </option>
                    ))}
                  </SelectInput>
                </Field>

                <Field label="Process name">
                  <TextInput
                    value={processForm.process_name}
                    onChange={(e) =>
                      updateProcessField("process_name", e.target.value)
                    }
                    maxLength={100}
                    required
                  />
                </Field>

                <Field label="Operating rule">
                  <SelectInput
                    value={processForm.operating_rule}
                    onChange={(e) =>
                      updateProcessField("operating_rule", e.target.value)
                    }
                  >
                    {OPERATING_RULES.map((rule) => (
                      <option key={rule} value={rule}>
                        {humanize(rule)}
                      </option>
                    ))}
                  </SelectInput>
                </Field>

                {processForm.operating_rule === "CUSTOM_DAYS" && (
                  <Field label="Operating days">
                    <WeekdayField
                      value={processForm.custom_operating_days}
                      onChange={(value) =>
                        updateProcessField("custom_operating_days", value)
                      }
                    />
                  </Field>
                )}

                <Field label="Shift type">
                  <SelectInput
                    value={processForm.shift_type}
                    onChange={(e) =>
                      updateProcessField("shift_type", e.target.value)
                    }
                  >
                    {PROCESS_SHIFT_TYPES.map((shift) => (
                      <option key={shift} value={shift}>
                        {humanize(shift)}
                      </option>
                    ))}
                  </SelectInput>
                </Field>

                <Field label="Shift start">
                  <TextInput
                    type="time"
                    value={processForm.shift_start_time}
                    onChange={(e) =>
                      updateProcessField("shift_start_time", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Shift end">
                  <TextInput
                    type="time"
                    value={processForm.shift_end_time}
                    onChange={(e) =>
                      updateProcessField("shift_end_time", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Minimum weekday staff">
                  <TextInput
                    type="number"
                    min="0"
                    value={processForm.min_staff_weekday}
                    onChange={(e) =>
                      updateProcessField("min_staff_weekday", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Minimum weekend staff">
                  <TextInput
                    type="number"
                    min="0"
                    value={processForm.min_staff_weekend}
                    onChange={(e) =>
                      updateProcessField("min_staff_weekend", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Minimum holiday staff">
                  <TextInput
                    type="number"
                    min="0"
                    value={processForm.min_staff_holiday}
                    onChange={(e) =>
                      updateProcessField("min_staff_holiday", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Process status">
                  <CheckField
                    label="Process is active"
                    checked={processForm.is_active}
                    onChange={(value) =>
                      updateProcessField("is_active", value)
                    }
                  />
                </Field>

                <Field label="Public holiday handling">
                  <CheckField
                    label="Observe public holidays"
                    checked={processForm.observe_public_holidays}
                    onChange={(value) =>
                      updateProcessField("observe_public_holidays", value)
                    }
                  />
                </Field>
              </div>
            )}

            {modal.type === "assignment" && (
              <div className="sr-form-grid">
                <Field label="Employee">
                  <SelectInput
                    value={assignmentForm.employee_id}
                    onChange={(e) =>
                      updateAssignmentField("employee_id", e.target.value)
                    }
                    required
                  >
                    <option value="">Select employee</option>
                    {employees
                      .filter((employee) => employee.is_active)
                      .map((employee) => (
                        <option key={employee.id} value={employee.id}>
                          {employee.full_name} · {employee.employee_code}
                        </option>
                      ))}
                  </SelectInput>
                </Field>

                <Field label="Process">
                  <SelectInput
                    value={assignmentForm.brand_process_id}
                    onChange={(e) =>
                      updateAssignmentField("brand_process_id", e.target.value)
                    }
                    required
                  >
                    <option value="">Select process</option>
                    {processes
                      .filter((process) => process.is_active)
                      .map((process) => (
                        <option key={process.id} value={process.id}>
                          {process.brand_name} · {process.process_name}
                        </option>
                      ))}
                  </SelectInput>
                </Field>

                <Field label="Assignment role">
                  <SelectInput
                    value={assignmentForm.assignment_role}
                    onChange={(e) =>
                      updateAssignmentField("assignment_role", e.target.value)
                    }
                  >
                    {ASSIGNMENT_ROLES.map((role) => (
                      <option key={role} value={role}>
                        {humanize(role)}
                      </option>
                    ))}
                  </SelectInput>
                </Field>

                <Field label="Workload weight (0–1)">
                  <TextInput
                    type="number"
                    min="0.01"
                    max="1"
                    step="0.05"
                    value={assignmentForm.workload_weight}
                    onChange={(e) =>
                      updateAssignmentField("workload_weight", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Priority rank">
                  <TextInput
                    type="number"
                    min="1"
                    value={assignmentForm.priority_rank}
                    onChange={(e) =>
                      updateAssignmentField("priority_rank", e.target.value)
                    }
                    required
                  />
                </Field>

                <Field label="Assignment status">
                  <CheckField
                    label="Assignment is active"
                    checked={assignmentForm.is_active}
                    onChange={(value) =>
                      updateAssignmentField("is_active", value)
                    }
                  />
                </Field>
              </div>
            )}
          </form>
        </Modal>
      )}
    </>
  );
}

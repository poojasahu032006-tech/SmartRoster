
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import {
  Alert,
  Button,
  EmptyState,
  Field,
  LoadingState,
  Modal,
  PageIntro,
  SelectInput,
  TextInput,
  TextArea,
} from "../components/ui";

const blankForm = {
  name: "",
  description: "",
  pod_lead_id: "",
};

export default function PodsPage({ user }) {
  const isAdmin = user?.role === "ADMIN";

  const [pods, setPods] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [modal, setModal] = useState(null);
  const [form, setForm] = useState(blankForm);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [podRes, employeeRes] = await Promise.all([
        api.pods.list(),
        api.employees.list(),
      ]);

      setPods(podRes.data || []);
      setEmployees(employeeRes.data || []);
    } catch (err) {
      setError(err.message || "Unable to load pod records.");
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
    if (!isAdmin) return;

    setForm(blankForm);
    setModal({ mode: "create" });
    setError("");
  }

  function openEdit(pod) {
    if (!isAdmin) return;

    setForm({
      name: pod.name || "",
      description: pod.description || "",
      pod_lead_id: pod.pod_lead_id ? String(pod.pod_lead_id) : "",
    });
    setModal({ mode: "edit", pod });
    setError("");
  }

  function closeModal() {
    if (saving) return;
    setModal(null);
    setError("");
  }

  async function handleSubmit(event) {
    event.preventDefault();

    if (!isAdmin || !modal) return;

    setError("");
    setSuccess("");

    if (!form.name.trim()) {
      setError("Pod name is required.");
      return;
    }

    setSaving(true);

    try {
      if (modal.mode === "create") {
        await api.pods.create({
          name: form.name.trim(),
          description: form.description.trim(),
        });
        setSuccess("Pod created successfully.");
      } else {
        const payload = {
          name: form.name.trim(),
          description: form.description.trim(),
          pod_lead_id: form.pod_lead_id
            ? Number(form.pod_lead_id)
            : null,
        };

        await api.pods.update(modal.pod.id, payload);
        setSuccess("Pod updated successfully.");
      }

      setModal(null);
      await loadData();
    } catch (err) {
      setError(err.message || "Unable to save pod.");
    } finally {
      setSaving(false);
    }
  }

  const activeEmployees = employees.filter((employee) => employee.is_active);

  if (loading) {
    return <LoadingState label="Loading pod directory..." />;
  }

  return (
    <>
      <PageIntro
        title="Pod Management"
        detail="Organize operational teams, review pod capacity and assign pod leads."
        actions={
          isAdmin ? (
            <Button variant="primary" onClick={openCreate}>
              + Add pod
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
          <span>Total pods</span>
          <strong>{pods.length}</strong>
          <p>Configured operational teams</p>
        </div>
        <div className="sr-kpi">
          <span>Employees</span>
          <strong>{employees.length}</strong>
          <p>Across all pods</p>
        </div>
        <div className="sr-kpi">
          <span>Active employees</span>
          <strong>{activeEmployees.length}</strong>
          <p>Currently active team members</p>
        </div>
        <div className="sr-kpi">
          <span>Assigned pod leads</span>
          <strong>{pods.filter((pod) => pod.pod_lead_id).length}</strong>
          <p>Pods with a designated lead</p>
        </div>
      </div>

      <section className="sr-card">
        <div className="sr-card-head">
          <div>
            <h2>Operational pods</h2>
            <p>View team composition and maintain pod leadership.</p>
          </div>
          <Button onClick={loadData} disabled={loading}>
            Refresh
          </Button>
        </div>

        {pods.length ? (
          <div className="sr-table-wrap">
            <table className="sr-table">
              <thead>
                <tr>
                  <th>Pod</th>
                  <th>Description</th>
                  <th>Pod lead</th>
                  <th>Employees</th>
                  <th>Brands</th>
                  {isAdmin && <th>Action</th>}
                </tr>
              </thead>
              <tbody>
                {pods.map((pod) => (
                  <tr key={pod.id}>
                    <td>
                      <strong>{pod.name}</strong>
                      <div className="sr-muted">Pod #{pod.id}</div>
                    </td>
                    <td>{pod.description || "—"}</td>
                    <td>{pod.pod_lead_name || "Not assigned"}</td>
                    <td>{pod.employee_count ?? 0}</td>
                    <td>{pod.brand_count ?? 0}</td>
                    {isAdmin && (
                      <td>
                        <Button onClick={() => openEdit(pod)}>
                          Edit pod
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title="No pods configured"
            detail="Create an operational pod to organize employees and brands."
            action={
              isAdmin ? (
                <Button variant="primary" onClick={openCreate}>
                  Add pod
                </Button>
              ) : null
            }
          />
        )}
      </section>

      {modal && isAdmin && (
        <Modal
          title={modal.mode === "create" ? "Create pod" : "Edit pod"}
          onClose={closeModal}
          footer={
            <>
              <Button onClick={closeModal} disabled={saving}>
                Cancel
              </Button>
              <Button
                variant="primary"
                type="submit"
                form="pod-form"
                busy={saving}
              >
                Save pod
              </Button>
            </>
          }
        >
          {error && <Alert tone="danger">{error}</Alert>}

          <form id="pod-form" onSubmit={handleSubmit}>
            <Field label="Pod name">
              <TextInput
                value={form.name}
                onChange={(event) => updateField("name", event.target.value)}
                maxLength={100}
                required
              />
            </Field>

            <Field label="Description">
              <TextArea
                value={form.description}
                onChange={(event) => updateField("description", event.target.value)}
                rows={3}
                placeholder="Describe this pod's responsibilities..."
              />
            </Field>

            {modal.mode === "edit" && (
              <Field label="Pod lead">
                <SelectInput
                  value={form.pod_lead_id}
                  onChange={(event) => updateField("pod_lead_id", event.target.value)}
                >
                  <option value="">No pod lead assigned</option>
                  {employees
                    .filter(
                      (employee) =>
                        employee.role_title === "POD_LEAD" &&
                        String(employee.pod_id) === String(modal.pod.id)
                    )
                    .map((employee) => (
                      <option key={employee.id} value={employee.id}>
                        {employee.full_name} ({employee.employee_code})
                      </option>
                    ))}
                </SelectInput>
                <p className="sr-muted">
                  Only employees with the POD_LEAD role in this pod can be assigned.
                </p>
              </Field>
            )}
          </form>
        </Modal>
      )}
    </>
  );
}

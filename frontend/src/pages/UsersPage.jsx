
import { useEffect, useState } from "react";
import { auth } from "../api/client";

export default function UsersPage() {
  const [users, setUsers] = useState([]);
  const [roles, setRoles] = useState({});
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function loadUsers() {
    setLoading(true);
    setError("");

    try {
      const data = await auth.users();
      setUsers(data.users || []);
      setRoles(
        Object.fromEntries(
          (data.users || []).map((user) => [user.id, user.role])
        )
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadUsers();
  }, []);

  async function saveRole(id) {
    setSavingId(id);
    setError("");
    setMessage("");

    try {
      await auth.updateUserRole(id, roles[id]);
      setMessage("User role updated successfully.");
      await loadUsers();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingId(null);
    }
  }

  async function toggleUserStatus(user) {
    const action = user.is_active ? "deactivate" : "reactivate";

    const confirmed = window.confirm(
      `Are you sure you want to ${action} ${user.full_name} (${user.email})?`
    );

    if (!confirmed) return;

    setSavingId(user.id);
    setError("");
    setMessage("");

    try {
      await auth.updateUserStatus(user.id, !user.is_active);

      setMessage(
        user.is_active
          ? "User account deactivated successfully."
          : "User account reactivated successfully."
      );

      await loadUsers();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingId(null);
    }
  }

  return (
    <section className="sr-page">
      <div className="sr-page-header">
        <div>
          <h2>User Management</h2>
          <p>Manage workspace accounts and access roles.</p>
        </div>

        <button type="button" onClick={loadUsers} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}

      {loading ? (
        <p>Loading users...</p>
      ) : (
        <div className="sr-card">
          <div style={{ overflowX: "auto" }}>
            <table
              style={{
                width: "100%",
                borderCollapse: "collapse",
                minWidth: 850,
              }}
            >
              <thead>
                <tr>
                  <th style={{ textAlign: "left", padding: 12 }}>Name</th>
                  <th style={{ textAlign: "left", padding: 12 }}>Email</th>
                  <th style={{ textAlign: "left", padding: 12 }}>Current Role</th>
                  <th style={{ textAlign: "left", padding: 12 }}>Change Role</th>
                  <th style={{ textAlign: "left", padding: 12 }}>Status</th>
                  <th style={{ textAlign: "left", padding: 12 }}>Action</th>
                </tr>
              </thead>

              <tbody>
                {users.map((user) => (
                  <tr key={user.id}>
                    <td style={{ padding: 12 }}>{user.full_name}</td>

                    <td style={{ padding: 12 }}>{user.email}</td>

                    <td style={{ padding: 12 }}>{user.role}</td>

                    <td style={{ padding: 12 }}>
                      <select
                        value={roles[user.id] || user.role}
                        disabled={!user.is_active || savingId === user.id}
                        onChange={(e) =>
                          setRoles((prev) => ({
                            ...prev,
                            [user.id]: e.target.value,
                          }))
                        }
                      >
                        <option value="ADMIN">Admin</option>
                        <option value="MANAGER">Manager</option>
                        <option value="VIEWER">Viewer</option>
                      </select>
                    </td>

                    <td style={{ padding: 12 }}>
                      {user.is_active ? "Active" : "Inactive"}
                    </td>

                    <td style={{ padding: 12 }}>
                      <div
                        style={{
                          display: "flex",
                          gap: 8,
                          alignItems: "center",
                        }}
                      >
                        <button
                          type="button"
                          disabled={
                            !user.is_active ||
                            roles[user.id] === user.role ||
                            savingId === user.id
                          }
                          onClick={() => saveRole(user.id)}
                        >
                          Save
                        </button>

                        <button
                          type="button"
                          disabled={savingId === user.id}
                          onClick={() => toggleUserStatus(user)}
                          style={{
                            color: user.is_active ? "#b42318" : "#067647",
                          }}
                        >
                          {savingId === user.id
                            ? "Please wait..."
                            : user.is_active
                              ? "Deactivate"
                              : "Reactivate"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {!users.length && <p>No users found.</p>}
        </div>
      )}
    </section>
  );
}

import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";

const blankRule = {
  target: "aws_ec2",
  name: "",
  protocol: "tcp",
  port: "443",
  source_cidr: "",
  description: "",
  enabled: true,
};

export default function SecurityRules() {
  const [rules, setRules] = useState([]);
  const [events, setEvents] = useState([]);
  const [form, setForm] = useState(blankRule);
  const [editingId, setEditingId] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const loadRules = useCallback(async () => {
    try {
      const [savedRules, ruleEvents] = await Promise.all([api.rules(), api.ruleEvents()]);
      setRules(savedRules);
      setEvents(ruleEvents);
      setError("");
    } catch (requestError) {
      setError(requestError.message);
    }
  }, []);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  function updateField(event) {
    const { name, value, type, checked } = event.target;
    setForm((current) => ({ ...current, [name]: type === "checkbox" ? checked : value }));
  }

  async function saveRule(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const payload = { ...form, port: Number(form.port) };
      if (editingId) {
        await api.updateRule(editingId, payload);
        setMessage("Saved rule changes in BridgeOps.");
      } else {
        await api.createRule(payload);
        setMessage("Saved rule in BridgeOps. It has not been applied to infrastructure.");
      }
      setForm(blankRule);
      setEditingId("");
      await loadRules();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  function editRule(rule) {
    setEditingId(rule.id);
    setForm({
      target: rule.target,
      name: rule.name,
      protocol: rule.protocol,
      port: String(rule.port),
      source_cidr: rule.source_cidr,
      description: rule.description,
      enabled: rule.enabled,
    });
    setMessage("");
  }

  async function deleteRule(rule) {
    const effect = rule.applied_configuration
      ? " BridgeOps will remove only its tracked applied permission."
      : " No applied permission is currently tracked.";
    if (!window.confirm(`Delete saved rule "${rule.name}"?${effect}`)) return;
    setError("");
    setMessage("");
    try {
      await api.deleteRule(rule.id);
      if (editingId === rule.id) {
        setEditingId("");
        setForm(blankRule);
      }
      setMessage("Deleted the saved BridgeOps rule and removed its tracked applied permission, if any.");
      await loadRules();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function applyRule(rule) {
    const opensToEveryone = rule.source_cidr === "0.0.0.0/0" || rule.source_cidr === "::/0";
    if (
      opensToEveryone &&
      !window.confirm(`Apply ${rule.protocol.toUpperCase()} ${rule.port} from all IP addresses to ${rule.target}?`)
    ) return;
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const result = await api.applyRule(rule.id, opensToEveryone);
      setMessage(result.application_status === "applied"
        ? `Applied ${rule.name} to ${rule.target}.`
        : `Removed the applied permission for ${rule.name} from ${rule.target}.`);
      await loadRules();
    } catch (requestError) {
      await loadRules();
      setError(`Rule was not applied: ${requestError.message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Access policy</p>
          <h1>Security rules</h1>
          <p className="page-description">Saved rules and infrastructure-applied permissions are tracked separately.</p>
        </div>
      </div>
      {message && <div className="notice" role="status">{message}</div>}
      {error && <div className="notice error" role="alert">{error}</div>}
      <section className="card" style={{ marginBottom: 16 }}>
        <div className="card-heading">
          <div><h2>Firewall application history</h2><p>Latest apply and exact-revoke attempts, including failures.</p></div>
        </div>
        {events.length === 0 ? (
          <div className="empty-state">No infrastructure changes have been attempted.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Time</th><th>Target</th><th>Action</th><th>Status</th><th>Result</th></tr></thead>
              <tbody>
                {events.map((event) => (
                  <tr key={event.id}>
                    <td>{new Date(event.created_at).toLocaleString()}</td>
                    <td>{event.target}</td>
                    <td>{event.action}</td>
                    <td>{event.status}</td>
                    <td>{event.message || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <div className="grid two-column">
        <section className="card">
          <div className="card-heading">
            <div><h2>Saved rules</h2><p>Apply is an explicit infrastructure action.</p></div>
          </div>
          {rules.length === 0 ? (
            <div className="empty-state"><strong>No saved rules</strong>Add a rule to store it in BridgeOps.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Name</th><th>Target</th><th>Port</th><th>Source</th><th>Enabled</th><th>Infrastructure</th><th>Actions</th></tr></thead>
                <tbody>
                  {rules.map((rule) => (
                    <tr key={rule.id}>
                      <td>{rule.name}</td>
                      <td>{rule.target}</td>
                      <td>{rule.protocol.toUpperCase()} {rule.port}</td>
                      <td>{rule.source_cidr}</td>
                      <td>{rule.enabled ? "Yes" : "No"}</td>
                      <td>
                        <strong>{rule.application_status.replaceAll("_", " ")}</strong>
                        {rule.last_applied_at && <small>Last applied {new Date(rule.last_applied_at).toLocaleString()}</small>}
                        {rule.application_error && <small className="rule-application-error">{rule.application_error}</small>}
                      </td>
                      <td>
                        <div className="actions">
                          <button className="text-button" onClick={() => editRule(rule)} type="button">Edit</button>
                          <button className="text-button" disabled={busy} onClick={() => applyRule(rule)} type="button">{rule.enabled ? "Apply" : "Remove"}</button>
                          <button className="text-button" onClick={() => deleteRule(rule)} type="button">Delete</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section className="card">
          <div className="card-heading">
            <div><h2>{editingId ? "Edit rule" : "Add rule"}</h2><p>TCP/UDP inbound rule fields</p></div>
          </div>
          <form onSubmit={saveRule}>
            <div className="form-grid">
              <div className="field full">
                <label htmlFor="rule-name">Name</label>
                <input id="rule-name" maxLength={100} name="name" onChange={updateField} required value={form.name} />
              </div>
              <div className="field">
                <label htmlFor="rule-target">Target</label>
                <select id="rule-target" name="target" onChange={updateField} value={form.target}>
                  <option value="aws_ec2">AWS EC2</option>
                  <option value="virtualbox">VirtualBox</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="rule-protocol">Protocol</label>
                <select id="rule-protocol" name="protocol" onChange={updateField} value={form.protocol}>
                  <option value="tcp">TCP</option>
                  <option value="udp">UDP</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="rule-port">Port</label>
                <input id="rule-port" max="65535" min="1" name="port" onChange={updateField} required type="number" value={form.port} />
              </div>
              <div className="field">
                <label htmlFor="rule-cidr">Source CIDR</label>
                <input id="rule-cidr" name="source_cidr" onChange={updateField} placeholder="203.0.113.8/32" required value={form.source_cidr} />
              </div>
              <div className="field full">
                <label htmlFor="rule-description">Description</label>
                <textarea id="rule-description" maxLength={500} name="description" onChange={updateField} value={form.description} />
              </div>
              <label className="checkbox-field">
                <input checked={form.enabled} name="enabled" onChange={updateField} type="checkbox" />
                Enabled
              </label>
            </div>
            <div className="form-actions">
              <button className="button" disabled={busy} type="submit">{busy ? "Saving…" : editingId ? "Save changes" : "Save rule"}</button>
              {editingId && <button className="button secondary" onClick={() => { setEditingId(""); setForm(blankRule); }} type="button">Cancel edit</button>}
            </div>
          </form>
        </section>
      </div>
    </>
  );
}

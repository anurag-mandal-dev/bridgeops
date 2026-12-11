import { useState } from "react";
import { api } from "../api/client.js";

const targetsByMode = {
  public: "aws_ec2",
  private: "virtualbox",
  hybrid: "both",
  lambda: "aws_lambda",
};

export default function NewDeployment({ onCreated }) {
  const [form, setForm] = useState({
    project_name: "",
    repository_url: "",
    branch: "main",
    deployment_mode: "public",
  });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [savedId, setSavedId] = useState("");

  function updateField(event) {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }));
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    setError("");
    setSavedId("");

    let deployment;
    try {
      deployment = await api.createDeployment({
        ...form,
        target: targetsByMode[form.deployment_mode],
      });
      setSavedId(deployment.id);
    } catch (requestError) {
      setError(requestError.message);
      setBusy(false);
      return;
    }

    try {
      await api.triggerDeployment(deployment.id);
      setMessage(`Deployment ${deployment.id} was submitted to Jenkins.`);
    } catch (requestError) {
      setError(`Record ${deployment.id} was saved, but Jenkins could not be triggered: ${requestError.message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Release workflow</p>
          <h1>New deployment</h1>
          <p className="page-description">Choose a repository and deployment target. The API validates target/mode combinations.</p>
        </div>
      </div>
      {message && <div className="notice" role="status">{message}</div>}
      {error && <div className="notice error" role="alert">{error}</div>}
      <section className="card form-card">
        <form onSubmit={submit}>
          <div className="form-grid">
            <div className="field full">
              <label htmlFor="project_name">Project name</label>
              <input
                autoComplete="off"
                id="project_name"
                maxLength={100}
                name="project_name"
                onChange={updateField}
                required
                value={form.project_name}
              />
            </div>
            <div className="field full">
              <label htmlFor="repository_url">Git repository URL</label>
              <input
                autoComplete="url"
                id="repository_url"
                name="repository_url"
                onChange={updateField}
                placeholder="https://github.com/owner/repository"
                required
                type="url"
                value={form.repository_url}
              />
              <span className="field-hint">Use an HTTPS or SSH-accessible trusted repository. Credentials must not be embedded in the URL.</span>
            </div>
            <div className="field">
              <label htmlFor="branch">Branch</label>
              <input
                id="branch"
                maxLength={255}
                name="branch"
                onChange={updateField}
                required
                value={form.branch}
              />
            </div>
            <div className="field">
              <label htmlFor="deployment_mode">Deployment mode</label>
              <select id="deployment_mode" name="deployment_mode" onChange={updateField} value={form.deployment_mode}>
                <option value="public">Public — AWS EC2</option>
                <option value="private">Private — VirtualBox</option>
                <option value="hybrid">Hybrid — both targets</option>
                <option value="lambda">Serverless — AWS Lambda</option>
              </select>
            </div>
            <div className="field full">
              <label htmlFor="target_preview">Resolved target</label>
              <input id="target_preview" readOnly value={targetsByMode[form.deployment_mode]} />
            </div>
          </div>
          <div className="form-actions">
            <button className="button" disabled={busy} type="submit">
              {busy ? "Submitting…" : "Create and trigger deployment"}
            </button>
            {savedId && (
              <button className="button secondary" onClick={onCreated} type="button">
                View saved deployment
              </button>
            )}
            <span className="field-hint">The request is saved before Jenkins is contacted.</span>
          </div>
        </form>
      </section>
    </>
  );
}

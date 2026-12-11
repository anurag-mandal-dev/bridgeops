import { useEffect, useState } from "react";
import { api } from "../api/client.js";

function Status({ value }) {
  return <span className={`status-pill ${String(value).toLowerCase()}`}>{value}</span>;
}

export default function Overview() {
  const [data, setData] = useState({ health: null, targets: [], deployments: [] });
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([api.health(), api.targets(), api.deployments()])
      .then(([health, targets, deployments]) => {
        if (active) setData({ health, targets, deployments });
      })
      .catch((requestError) => {
        if (active) setError(requestError.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const counts = data.deployments.reduce(
    (result, deployment) => {
      result.total += 1;
      if (deployment.status === "success") result.success += 1;
      if (deployment.status === "failed") result.failed += 1;
      if (["queued", "running"].includes(deployment.status)) result.active += 1;
      return result;
    },
    { total: 0, success: 0, failed: 0, active: 0 },
  );

  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Control plane</p>
          <h1>Overview</h1>
          <p className="page-description">A live view of configured targets and recent deployment activity.</p>
        </div>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="grid stats-grid">
        <article className="stat-card">
          <div className="stat-label">API status</div>
          <div className="stat-value">{data.health?.api === "ok" ? "Ready" : "—"}</div>
          <div className="stat-hint">Database: {data.health?.database || "not checked"}</div>
        </article>
        <article className="stat-card">
          <div className="stat-label">Total deployments</div>
          <div className="stat-value">{counts.total}</div>
          <div className="stat-hint">Persisted in the local database</div>
        </article>
        <article className="stat-card">
          <div className="stat-label">In progress</div>
          <div className="stat-value">{counts.active}</div>
          <div className="stat-hint">Queued or running</div>
        </article>
        <article className="stat-card">
          <div className="stat-label">Successful / failed</div>
          <div className="stat-value">{counts.success} / {counts.failed}</div>
          <div className="stat-hint">Reported by the deployment record</div>
        </article>
      </div>
      <div className="grid two-column">
        <section className="card">
          <div className="card-heading">
            <div>
              <h2>Recent deployments</h2>
              <p>Latest records from the API</p>
            </div>
          </div>
          {error ? (
            <div className="empty-state">Deployment data is unavailable.</div>
          ) : data.deployments.length === 0 ? (
            <div className="empty-state"><strong>No deployments yet</strong>Create a deployment request to see it here.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Project</th><th>Target</th><th>Status</th></tr></thead>
                <tbody>
                  {data.deployments.slice(0, 6).map((deployment) => (
                    <tr key={deployment.id}>
                      <td>{deployment.project_name}</td>
                      <td>{deployment.target}</td>
                      <td><Status value={deployment.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section className="card">
          <div className="card-heading">
            <div>
              <h2>Deployment targets</h2>
              <p>Configured status is not a connectivity check</p>
            </div>
          </div>
          <div className="target-list">
            {data.targets.map((target) => (
              <div className="target-row" key={target.id}>
                <div>
                  <div className="target-name">{target.name}</div>
                  <div className="target-meta">
                    {target.detail || (target.connected ? "Control-plane check passed" : "Not configured or not checked")}
                  </div>
                </div>
                <Status value={target.connected ? "connected" : target.status || (target.configured ? "configured" : "unavailable")} />
              </div>
            ))}
            {!error && data.targets.length === 0 && <div className="empty-state">Target status is unavailable.</div>}
          </div>
        </section>
      </div>
    </>
  );
}

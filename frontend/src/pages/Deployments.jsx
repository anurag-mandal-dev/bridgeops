import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";

function formatTime(value) {
  return value ? new Date(value).toLocaleString() : "—";
}

function safeBuildUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

export default function Deployments() {
  const [items, setItems] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const loadList = useCallback(async () => {
    try {
      setItems(await api.deployments());
      setError("");
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (!selectedId) {
      setSelected(null);
      return undefined;
    }

    let timer;
    let active = true;
    const pollDetail = async () => {
      try {
        const detail = await api.deployment(selectedId);
        if (!active) return;
        setSelected(detail);
        if (["queued", "running"].includes(detail.status)) {
          timer = setTimeout(pollDetail, 4000);
        } else {
          loadList();
        }
      } catch (requestError) {
        if (active) setError(requestError.message);
      }
    };
    pollDetail();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [selectedId, loadList]);

  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Release history</p>
          <h1>Deployments</h1>
          <p className="page-description">Persisted deployment records and live detail polling for active work.</p>
        </div>
        <button className="button secondary" onClick={loadList} type="button">Refresh</button>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <section className="card">
        {loading ? (
          <p className="loading">Loading deployment history…</p>
        ) : items.length === 0 ? (
          <div className="empty-state"><strong>No deployment records</strong>Created requests will appear here.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Project</th><th>Mode</th><th>Target</th><th>Status</th><th>Created</th><th>Details</th></tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.project_name}</td>
                    <td>{item.deployment_mode}</td>
                    <td>{item.target}</td>
                    <td><span className={`status-pill ${item.status}`}>{item.status}</span></td>
                    <td>{formatTime(item.created_at)}</td>
                    <td><button className="text-button" onClick={() => setSelectedId(item.id)} type="button">View details</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {selected && (
        <section aria-live="polite" className="card detail-card" style={{ marginTop: 16 }}>
          <div className="card-heading">
            <div>
              <h2>{selected.project_name}</h2>
              <p>Deployment ID <span className="inline-code">{selected.id}</span></p>
            </div>
            <div className="actions">
              <span className={`status-pill ${selected.status}`}>{selected.status}</span>
              <button className="text-button" onClick={() => setSelectedId("")} type="button">Close</button>
            </div>
          </div>
          <dl className="details-grid">
            <div><dt>Repository</dt><dd>{selected.repository_url}</dd></div>
            <div><dt>Branch</dt><dd>{selected.branch}</dd></div>
            <div><dt>Target</dt><dd>{selected.target}</dd></div>
            <div><dt>Image tag</dt><dd>{selected.image_tag || "Not assigned"}</dd></div>
            <div><dt>Created</dt><dd>{formatTime(selected.created_at)}</dd></div>
            <div><dt>Completed</dt><dd>{formatTime(selected.completed_at)}</dd></div>
            <div><dt>Jenkins build</dt><dd>{selected.jenkins_build_number || "Not assigned"}</dd></div>
            {selected.error_message && <div><dt>Error</dt><dd>{selected.error_message}</dd></div>}
          </dl>
          {safeBuildUrl(selected.jenkins_build_url) && (
            <p><a className="text-button" href={safeBuildUrl(selected.jenkins_build_url)} rel="noreferrer" target="_blank">Open Jenkins build</a></p>
          )}
          {selected.target_result && Object.keys(selected.target_result).length > 0 && (
            <pre className="result-block">{JSON.stringify(selected.target_result, null, 2)}</pre>
          )}
        </section>
      )}
    </>
  );
}

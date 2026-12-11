import { useEffect, useState } from "react";
import { api } from "../api/client.js";

const integrationLabels = {
  jenkins: ["Jenkins", "Pipeline trigger and status callbacks"],
  aws: ["AWS", "AWS account integrations"],
  aws_ec2: ["AWS EC2", "Configured EC2 instance and security group"],
  aws_lambda: ["AWS Lambda", "Configured Lambda function"],
  virtualbox: ["VirtualBox", "Configured private Ubuntu guest"],
  database: ["SQLite database", "Local deployment and rule persistence"],
};

export default function Settings() {
  const [config, setConfig] = useState(null);
  const [targets, setTargets] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([api.config(), api.targets()])
      .then(([configResponse, targetResponse]) => {
        if (active) {
          setConfig(configResponse.integrations);
          setTargets(targetResponse);
        }
      })
      .catch((requestError) => {
        if (active) setError(requestError.message);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Environment</p>
          <h1>Infrastructure</h1>
          <p className="page-description">Readiness flags only. Secret values are never returned by the API.</p>
        </div>
      </div>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="grid two-column">
        <section className="card">
          <div className="card-heading"><div><h2>Integration readiness</h2><p>Values are derived from backend configuration.</p></div></div>
          <div className="settings-list">
            {Object.entries(integrationLabels).map(([key, [name, description]]) => (
              <div className="setting-row" key={key}>
                <div>
                  <div className="setting-name">{name}</div>
                  <div className="setting-description">{description}</div>
                </div>
                <span className={`status-pill ${config?.[key] ? "configured" : "unavailable"}`}>
                  {config ? (config[key] ? "configured" : "not configured") : "loading"}
                </span>
              </div>
            ))}
          </div>
        </section>
        <section className="card">
          <div className="card-heading"><div><h2>Target status</h2><p>Control-plane checks do not replace a deployment health check.</p></div></div>
          <div className="settings-list">
            {targets.map((target) => (
              <div className="setting-row" key={target.id}>
                <div>
                  <div className="setting-name">{target.name}</div>
                  <div className="setting-description">{target.detail || target.id}</div>
                </div>
                <span className={`status-pill ${target.connected ? "connected" : target.status || "unavailable"}`}>
                  {target.connected ? "connected" : String(target.status || (target.configured ? "not_checked" : "not_configured")).replaceAll("_", " ")}
                </span>
              </div>
            ))}
            {!error && config && targets.length === 0 && <p className="empty-state">No target readiness data was returned.</p>}
          </div>
        </section>
      </div>
    </>
  );
}

import os

from flask import Flask, jsonify

app = Flask(__name__)


@app.get("/")
def index():
    return jsonify(
        {
            "app": "BridgeOps sample application",
            "version": os.getenv("APP_VERSION", "0.1.0"),
            "environment": os.getenv("DEPLOYMENT_ENV", "development"),
        }
    )


@app.get("/health")
def health():
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)

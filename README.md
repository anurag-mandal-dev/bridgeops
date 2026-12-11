# BridgeOps

BridgeOps is a hybrid-cloud deployment management prototype. React/Vite provides the dashboard; FastAPI and SQLite store deployment and firewall state; Jenkins is the CI/CD engine. Jenkins can deploy a Docker image to a configured AWS EC2 instance, a VirtualBox Ubuntu VM, or both. A separate path packages and updates an existing AWS Lambda function.

The adapters and pipeline are implemented, but live infrastructure work is not claimed complete: no Jenkins server, AWS account/resources, or VirtualBox VM has been configured in this workspace. See [PROGRESS.md](./PROGRESS.md) for verified and pending items.

## Prerequisites

- Python 3.11+ (validated here with Python 3.13)
- Node.js 20.19+ or 22.12+ and npm
- Docker Desktop or Docker Engine
- Git
- Optional for deployment: Jenkins LTS, AWS account and resources, VirtualBox with an Ubuntu guest

The local dashboard and API can run without Jenkins, AWS, or VirtualBox credentials.

## Local setup and run

From the project root in PowerShell:

```powershell
Copy-Item .env.example .env
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

Start the backend in one terminal:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

The API is at `http://localhost:8000/`; OpenAPI docs are at `http://localhost:8000/docs`. Start the frontend in another terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). The dashboard reads real API/database data. Do not bind the API to a public interface without adding authentication and network controls; the prototype is intended for a trusted development network.

## Tests and local sample container

From the project root:

```powershell
Set-Location backend
& ..\.venv\Scripts\python.exe -m pytest tests

Set-Location ..\frontend
npm run lint
npm run build

Set-Location ..\sample-app
& ..\.venv\Scripts\python.exe -m pytest tests
docker build --tag bridgeops-sample:local-demo .
docker run --rm -p 8001:8000 -e APP_VERSION=local-demo -e DEPLOYMENT_ENV=local bridgeops-sample:local-demo
```

In another terminal, `curl.exe --fail http://localhost:8001/health` should return `{"status":"ok"}`. To test the Lambda handler locally:

```powershell
Set-Location sample-lambda
& ..\.venv\Scripts\python.exe -m pytest tests
```

## Jenkins setup (required for deployment)

1. Install Jenkins LTS and the Pipeline, Git, Credentials Binding, and SSH Agent plugins. Use a Linux/WSL2 agent because the pipeline uses Bash. Ensure the agent has Git, Python 3, pytest, Docker, `ssh`, `scp`, `curl`, `gzip`, `zip`, and AWS CLI v2. The agent must reach the Git repository, backend callback URL, EC2 host, and private VM.
2. Create a Pipeline job named `bridgeops-deploy`, configured from this project Git repository with script path `jenkins/Jenkinsfile`.
3. Add a Jenkins Secret text credential named `bridgeops-callback-token`. Copy the same high-entropy value into backend `JENKINS_CALLBACK_TOKEN`; for example, generate one using `py -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. Create a restricted Jenkins API user and API token. Put `JENKINS_URL`, `JENKINS_JOB=bridgeops-deploy`, `JENKINS_USER`, `JENKINS_API_TOKEN`, `BACKEND_CALLBACK_URL`, and exact HTTPS `GIT_REPOSITORY_ALLOWLIST` values in the protected backend `.env` and Jenkins environment as applicable. The backend triggers `buildWithParameters` asynchronously with Basic auth and CSRF crumb handling.
5. Add Jenkins environment variables for the configured targets:
   - EC2: `AWS_EC2_HOST`, `AWS_EC2_SSH_USER`, `AWS_EC2_APP_PORT=80`, `AWS_EC2_SSH_CREDENTIAL_ID=aws-ec2-ssh-key`.
   - VirtualBox: `PRIVATE_VM_HOST`, `PRIVATE_VM_SSH_USER`, `PRIVATE_VM_APP_PORT=8000`, `PRIVATE_VM_SSH_CREDENTIAL_ID=private-vm-ssh-key`.
   - Lambda: `AWS_REGION`, `AWS_LAMBDA_FUNCTION_NAME`, `AWS_LAMBDA_CREDENTIAL_ID=aws-lambda-deploy`.
6. Store the EC2 and VM private SSH keys in Jenkins Credentials as SSH username/private key credentials with IDs `aws-ec2-ssh-key` and `private-vm-ssh-key`. Verify host fingerprints and seed the Jenkins agent's `known_hosts`; strict host-key checking is enabled.
7. For Lambda, create a Jenkins Username/Password credential with ID `aws-lambda-deploy`, using a least-privilege AWS access key and secret. The IAM identity needs `lambda:UpdateFunctionCode` and `lambda:GetFunctionConfiguration` scoped to the one pre-created function. No public Lambda URL is created by this pipeline.

The Jenkinsfile supports Public/EC2, Private/VirtualBox, Hybrid/both, and Lambda routes. Jenkinsfile execution and actual Jenkins callbacks have not been verified because Jenkins is not installed/configured here.

## AWS EC2 setup

1. Choose an AWS account and region. Supply an existing Ubuntu or Amazon Linux EC2 instance with Docker and SSH enabled.
2. Attach the configured Security Group. Permit the application port (default TCP 80) only to its intended audience. Permit SSH TCP 22 only from the operator's trusted public `/32`; never allow `0.0.0.0/0` or `::/0`.
3. Ensure the EC2 SSH user can run Docker without interactive sudo. The Jenkins host must reach the instance via port 22 and its `/health` endpoint via the app port.
4. Store the private key in Jenkins Credentials as `aws-ec2-ssh-key`. The backend does not need this SSH key.
5. Configure backend `.env`: `AWS_REGION`, `AWS_EC2_INSTANCE_ID`, `AWS_EC2_HOST`, `AWS_EC2_SSH_USER`, and `AWS_SECURITY_GROUP_ID`. Boto3 uses the backend process's AWS role/profile or `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.
6. For security-rule operations, grant the backend identity least privilege for describing the configured instance/group and authorizing/revoking ingress on only the selected Security Group. `ADMIN_SSH_CIDR` must be the trusted administrator CIDR; BridgeOps rejects world-open SSH and will not remove the configured administrator SSH permission.

The pipeline transfers the built image as a compressed Docker archive over SSH/SCP, replaces the stable `bridgeops-app` container, and requires a successful `/health` check. The image is tagged per deployment. No registry is required.

## VirtualBox and UFW setup

1. Install VirtualBox and create/use one Ubuntu Server VM. Install Docker and SSH in the guest. Configure bridged or host-only networking; keep the VM and its SSH port private.
2. Record the guest IP reachable from both the FastAPI host (for `VBoxManage` and UFW) and Jenkins (for deployment). On Windows, `VBOXMANAGE_PATH` is commonly `C:\Program Files\Oracle\VirtualBox\VBoxManage.exe`; on Linux it is typically `VBoxManage` on `PATH`.
3. Configure the VM SSH user for non-interactive Docker use. Store its SSH key in Jenkins Credentials as `private-vm-ssh-key`; verify/seed the Jenkins agent's `known_hosts`.
4. Set backend `.env` values `VBOXMANAGE_PATH` (optional), `VIRTUALBOX_VM_NAME`, `PRIVATE_VM_HOST`, and `PRIVATE_VM_SSH_USER`. Set `VIRTUALBOX_AUTO_START=true` only to opt into starting this single configured VM.
5. For BridgeOps UFW changes, install and activate UFW only after preserving SSH access. Before enabling it, add an SSH rule from the administrator's trusted `/32` and verify the active session. Configure `ADMIN_SSH_CIDR` in backend `.env`. The backend also needs a protected private key path in `PRIVATE_VM_FIREWALL_SSH_KEY_PATH`, network/host-key access to the guest, and non-interactive permission to run UFW. Never store that key in Git or expose the VM publicly. The code only issues validated, exact `ufw allow` / `ufw delete` operations and refuses to remove the configured admin SSH access.
6. Configure Jenkins variables `PRIVATE_VM_HOST`, `PRIVATE_VM_SSH_USER`, `PRIVATE_VM_APP_PORT=8000`, and `PRIVATE_VM_SSH_CREDENTIAL_ID=private-vm-ssh-key`.

The backend's UFW SSH key is separate from the key held by Jenkins. If you do not want the backend to hold a protected VM key, leave UFW unconfigured; apply operations fail explicitly and saved rules are not presented as applied.

## AWS Lambda setup

Create one Python Lambda function in the selected region and grant the Jenkins deploy identity only `lambda:UpdateFunctionCode` and `lambda:GetFunctionConfiguration` for its function ARN. Configure backend `AWS_REGION` and `AWS_LAMBDA_FUNCTION_NAME` for readiness; configure the matching Jenkins environment variables and `aws-lambda-deploy` credential. The function package contains `lambda_function.py` and has no external dependencies. After a successful Jenkins update, the deployment detail includes an AWS CLI invocation command. Invoke it through the AWS Console/CLI; BridgeOps does not create a Function URL or API Gateway.

## Configuration and secret handling

`.env.example` lists supported setting names and harmless placeholders. Copy it to `.env`; keep the populated file out of Git. Jenkins tokens, AWS keys, and SSH private keys must not go into frontend `VITE_*` variables. The UI displays only configuration/readiness flags.

## 3–5 minute demo sequence (after manual setup)

1. Open Overview and show API/database readiness and target status.
2. Submit a Public deployment for the allowlisted sample repository; open deployment details and the Jenkins build link, then verify the EC2 app's `/health`.
3. Submit Private, then Hybrid if both targets are reachable; show per-target status and the matching image tag. Do not describe a target as successful until its pipeline/health check completes.
4. Submit Lambda, then invoke the configured function with `{}` in the AWS Console or CLI and show the JSON response.
5. Save an inbound rule, apply it, and show both its infrastructure status and audit entry. Demonstrate that public SSH is rejected.

If any prerequisite is unavailable, use local unit tests only and label that integration **not live-tested**. Never treat a mocked AWS call, local container, or unvalidated Jenkinsfile as a successful cloud deployment.

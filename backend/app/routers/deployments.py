import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_env
from app.database import get_db
from app.models import Deployment, utc_now
from app.schemas import CallbackEvent, DeploymentCreate, DeploymentResponse
from app.services.jenkins_service import JenkinsNotConfiguredError, JenkinsServiceError, trigger_build

router = APIRouter(prefix="/api/deployments", tags=["deployments"])
callback_router = APIRouter(prefix="/api/internal/deployments", tags=["internal"])


def find_deployment(db: Session, deployment_id: str) -> Deployment:
    deployment = db.get(Deployment, deployment_id)
    if deployment is None:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return deployment


@router.get("", response_model=list[DeploymentResponse])
def list_deployments(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[Deployment]:
    return list(db.scalars(select(Deployment).order_by(Deployment.created_at.desc()).limit(limit)))


@router.post("", response_model=DeploymentResponse, status_code=status.HTTP_201_CREATED)
def create_deployment(payload: DeploymentCreate, db: Session = Depends(get_db)) -> Deployment:
    deployment = Deployment(
        project_name=payload.project_name,
        repository_url=str(payload.repository_url),
        branch=payload.branch,
        deployment_mode=payload.deployment_mode.value,
        target=payload.target.value,
        status="queued",
        target_result={},
    )
    db.add(deployment)
    db.commit()
    db.refresh(deployment)
    return deployment


@router.get("/{deployment_id}", response_model=DeploymentResponse)
def get_deployment(deployment_id: str, db: Session = Depends(get_db)) -> Deployment:
    return find_deployment(db, deployment_id)


@router.post("/{deployment_id}/trigger", response_model=DeploymentResponse)
def trigger_deployment(deployment_id: str, db: Session = Depends(get_db)) -> Deployment:
    deployment = find_deployment(db, deployment_id)
    if deployment.status != "queued" or deployment.jenkins_triggered:
        raise HTTPException(status_code=409, detail="Only queued deployments can be triggered")

    try:
        result = trigger_build(deployment)
    except JenkinsNotConfiguredError as exc:
        mark_trigger_failed(db, deployment, str(exc))
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except JenkinsServiceError as exc:
        mark_trigger_failed(db, deployment, str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    deployment.jenkins_queue_id = result.queue_id
    deployment.jenkins_build_url = result.queue_url
    deployment.jenkins_triggered = True
    deployment.image_tag = f"deployment-{deployment.id}"
    deployment.status = "queued"
    deployment.error_message = None
    deployment.updated_at = utc_now()
    db.commit()
    db.refresh(deployment)
    return deployment


def mark_trigger_failed(db: Session, deployment: Deployment, message: str) -> None:
    deployment.status = "failed"
    deployment.error_message = message
    deployment.updated_at = utc_now()
    deployment.completed_at = deployment.updated_at
    db.commit()


@callback_router.post("/{deployment_id}/events")
def receive_deployment_event(
    deployment_id: str,
    event: CallbackEvent,
    callback_token: str | None = Header(default=None, alias="X-BridgeOps-Callback-Token"),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    expected_token = get_env("JENKINS_CALLBACK_TOKEN") or ""
    if not expected_token:
        raise HTTPException(status_code=503, detail="Deployment callback authentication is not configured")
    if not callback_token or not hmac.compare_digest(callback_token, expected_token):
        raise HTTPException(status_code=401, detail="Invalid callback authentication")

    deployment = find_deployment(db, deployment_id)
    deployment.status = event.status
    if event.jenkins_queue_id is not None:
        deployment.jenkins_queue_id = event.jenkins_queue_id
    if event.jenkins_build_number is not None:
        deployment.jenkins_build_number = event.jenkins_build_number
    if event.jenkins_build_url is not None:
        deployment.jenkins_build_url = str(event.jenkins_build_url)
    if event.image_tag is not None:
        deployment.image_tag = event.image_tag
    if event.target_result is not None:
        deployment.target_result = event.target_result
    deployment.error_message = event.error_message
    deployment.updated_at = utc_now()
    if event.status in {"success", "failed", "cancelled"}:
        deployment.completed_at = deployment.updated_at
    db.commit()
    return {"status": "accepted"}

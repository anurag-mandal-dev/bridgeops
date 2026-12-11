from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SecurityRule, SecurityRuleEvent, utc_now
from app.schemas import (
    ApplySecurityRuleRequest,
    SecurityRuleEventResponse,
    SecurityRuleInput,
    SecurityRuleResponse,
)
from app.services.firewall_service import (
    FirewallOperationError,
    apply_rule as apply_firewall_rule,
    firewall_for,
    is_world_cidr,
    rule_configuration,
    same_permission,
)

router = APIRouter(prefix="/api/security/rules", tags=["security"])


def find_rule(db: Session, rule_id: str) -> SecurityRule:
    rule = db.get(SecurityRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Security rule not found")
    return rule


@router.get("", response_model=list[SecurityRuleResponse])
def list_rules(db: Session = Depends(get_db)) -> list[SecurityRule]:
    return list(db.scalars(select(SecurityRule).order_by(SecurityRule.created_at.desc())))


@router.get("/events", response_model=list[SecurityRuleEventResponse])
def list_rule_events(db: Session = Depends(get_db)) -> list[SecurityRuleEvent]:
    return list(
        db.scalars(
            select(SecurityRuleEvent)
            .order_by(SecurityRuleEvent.created_at.desc())
            .limit(100)
        )
    )


@router.post("", response_model=SecurityRuleResponse, status_code=status.HTTP_201_CREATED)
def create_rule(payload: SecurityRuleInput, db: Session = Depends(get_db)) -> SecurityRule:
    rule = SecurityRule(**payload.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.put("/{rule_id}", response_model=SecurityRuleResponse)
def update_rule(rule_id: str, payload: SecurityRuleInput, db: Session = Depends(get_db)) -> SecurityRule:
    rule = find_rule(db, rule_id)
    previous_configuration = rule.applied_configuration
    for field, value in payload.model_dump().items():
        setattr(rule, field, value)
    if previous_configuration:
        current_configuration = rule_configuration(rule) if rule.enabled else None
        if current_configuration is None or not same_permission(previous_configuration, current_configuration):
            rule.application_status = "out_of_sync"
            rule.application_error = "Saved rule differs from the configuration currently applied to infrastructure"
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: str, db: Session = Depends(get_db)) -> Response:
    rule = find_rule(db, rule_id)
    if rule.application_status in {"failed", "out_of_sync", "applying"}:
        raise HTTPException(
            status_code=409,
            detail="Rule state is not reconciled; apply it successfully before deleting",
        )
    if rule.applied_configuration:
        event = SecurityRuleEvent(
            rule_id=rule.id,
            target=rule.applied_configuration["target"],
            action="revoke",
            status="applying",
        )
        db.add(event)
        db.commit()
        try:
            firewall_for(rule.applied_configuration["target"]).remove(rule.applied_configuration)
        except FirewallOperationError as exc:
            event.status = "failed"
            event.message = str(exc)
            rule.application_status = "failed"
            rule.application_error = str(exc)
            db.commit()
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        event.status = "success"
        event.message = "Exact applied permission removed"
        db.commit()
    db.delete(rule)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{rule_id}/apply", response_model=SecurityRuleResponse)
def apply_saved_rule(
    rule_id: str,
    request: ApplySecurityRuleRequest,
    db: Session = Depends(get_db),
) -> SecurityRule:
    rule = find_rule(db, rule_id)
    if rule.enabled and is_world_cidr(rule.source_cidr) and not request.confirm_public_access:
        raise HTTPException(
            status_code=400,
            detail="Applying a rule open to all IP addresses requires explicit confirmation",
        )

    action = "apply" if rule.enabled else "revoke"
    event = SecurityRuleEvent(rule_id=rule.id, target=rule.target, action=action, status="applying")
    db.add(event)
    rule.application_status = "applying"
    rule.application_error = None
    db.commit()
    try:
        rule.applied_configuration = apply_firewall_rule(rule, rule.applied_configuration)
    except FirewallOperationError as exc:
        rule.application_status = "failed"
        rule.application_error = str(exc)
        event.status = "failed"
        event.message = str(exc)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    rule.application_status = "applied" if rule.applied_configuration else "not_applied"
    rule.application_error = None
    if rule.applied_configuration:
        rule.last_applied_at = utc_now()
    event.status = "success"
    event.message = "Validated firewall operation completed"
    db.commit()
    db.refresh(rule)
    return rule

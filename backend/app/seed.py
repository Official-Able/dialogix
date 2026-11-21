from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import models, schemas, services
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password


def seed() -> None:
    if settings.env.lower() != "production":
        models.Base.metadata.create_all(engine)
    with SessionLocal() as db:
        plan_specs = [
            {"slug":"free-pilot","name":"Free Pilot","duration_days":30,"max_accounts":2,"max_active_campaigns":1,"max_campaign_hours":6,"max_workspace_members":1,"monthly_ai_drafts":100,"max_campaign_messages":100,"report_retention_days":30,"is_free_trial":True,"price_minor":0,"show_price":True},
            {"slug":"starter","name":"Starter","duration_days":30,"max_accounts":3,"max_active_campaigns":1,"max_campaign_hours":12,"max_workspace_members":1,"monthly_ai_drafts":750,"max_campaign_messages":250,"report_retention_days":30,"is_free_trial":False,"price_minor":0,"show_price":False},
            {"slug":"professional","name":"Professional","duration_days":30,"max_accounts":5,"max_active_campaigns":3,"max_campaign_hours":24,"max_workspace_members":3,"monthly_ai_drafts":4000,"max_campaign_messages":500,"report_retention_days":90,"is_free_trial":False,"price_minor":0,"show_price":False},
            {"slug":"business","name":"Business","duration_days":30,"max_accounts":10,"max_active_campaigns":10,"max_campaign_hours":168,"max_workspace_members":10,"monthly_ai_drafts":15000,"max_campaign_messages":2000,"report_retention_days":365,"is_free_trial":False,"price_minor":0,"show_price":False},
            {"slug":"custom","name":"Custom","duration_days":30,"max_accounts":25,"max_active_campaigns":25,"max_campaign_hours":744,"max_workspace_members":25,"monthly_ai_drafts":50000,"max_campaign_messages":10000,"report_retention_days":730,"is_free_trial":False,"is_custom":True,"price_minor":0,"show_price":False},
        ]
        plans = {}
        for spec in plan_specs:
            item = db.scalar(select(models.Plan).where(models.Plan.slug == spec["slug"]))
            if not item:
                item = models.Plan(**spec, currency="NGN"); db.add(item); db.flush()
            else:
                for key, value in spec.items():
                    if key not in {"price_minor", "show_price"}: setattr(item, key, value)
            plans[spec["slug"]] = item
        if not settings.seed_demo:
            db.commit()
            print("Dialogix plan catalogue ready; demo users and workspace were not created")
            return

        ws = db.scalar(select(models.Workspace).order_by(models.Workspace.id).limit(1))
        if not ws:
            ws = models.Workspace(name="Datawizable Demo Workspace"); db.add(ws); db.flush()
        plan = plans["free-pilot"]

        admin = db.scalar(select(models.User).where(models.User.email == settings.seed_admin_email.lower()))
        if not admin:
            admin = models.User(email=settings.seed_admin_email.lower(), display_name="Datawizable Administrator", password_hash=hash_password(settings.seed_admin_password), is_platform_admin=True, email_verified_at=datetime.now(timezone.utc))
            db.add(admin); db.flush()

        customer = db.scalar(select(models.User).where(models.User.email == settings.seed_customer_email.lower()))
        if not customer:
            customer = models.User(email=settings.seed_customer_email.lower(), display_name="Dialogix Workspace Owner", password_hash=hash_password(settings.seed_customer_password), email_verified_at=datetime.now(timezone.utc))
            db.add(customer); db.flush()
        if not admin.email_verified_at: admin.email_verified_at = datetime.now(timezone.utc)
        if not customer.email_verified_at: customer.email_verified_at = datetime.now(timezone.utc)
        membership = db.scalar(select(models.WorkspaceMembership).where(models.WorkspaceMembership.workspace_id == ws.id, models.WorkspaceMembership.user_id == customer.id))
        if not membership:
            db.add(models.WorkspaceMembership(workspace_id=ws.id, user_id=customer.id, role=models.MembershipRole.owner))
        subscription = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == ws.id, models.Subscription.status == models.SubscriptionStatus.active))
        if not subscription:
            db.add(models.Subscription(workspace_id=ws.id, plan_id=plan.id, starts_at=datetime.now(timezone.utc), ends_at=datetime.now(timezone.utc) + timedelta(days=30)))
        elif settings.seed_demo and not subscription.payment_checkout_id:
            subscription.plan_id = plan.id

        accounts = list(db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.workspace_id == ws.id)))
        if not accounts:
            accounts = [models.TelegramAccount(workspace_id=ws.id, display_name=name, handle=f"@sim_{name.lower()}", persona=persona) for name, persona in [("Ada", "Analytical facilitator"), ("Tunde", "Practical operator"), ("Zainab", "Community advocate"), ("Chidi", "Curious challenger"), ("Nneka", "Evidence-focused summarizer")]]
            db.add_all(accounts); db.flush()
        group = db.scalar(select(models.TelegramGroup).where(models.TelegramGroup.workspace_id == ws.id))
        if not group:
            group = models.TelegramGroup(workspace_id=ws.id, title="Dialogix Simulation Room", disclosure_text="Some contributions are AI-assisted and reviewed by the administrator.")
            db.add(group); db.flush()
        campaign = db.scalar(select(models.Campaign).where(models.Campaign.workspace_id == ws.id))
        if not campaign:
            start = (datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(days=1)).replace(hour=16)
            data = schemas.CampaignInput(name="Community Innovation Discussion", group_id=group.id, start_at_utc=start, end_at_utc=start + timedelta(hours=5), timezone="Africa/Lagos", target_min=100, target_max=120, account_ids=[x.id for x in accounts])
            campaign = services.create_campaign(db, ws.id, data)
            db.add(models.Topic(campaign_id=campaign.id, title="Responsible AI", prompt="Discuss practical transparency and human review."))
            db.add_all([models.SourceMessage(campaign_id=campaign.id, body="How should teams disclose AI assistance in community discussions?", editable=False, tags="disclosure,governance"), models.SourceMessage(campaign_id=campaign.id, body="Offer one practical safeguard and explain why it matters.", editable=True, tags="safety")])
        db.commit(); print(f"Dialogix demo data ready for workspace {ws.id}")


if __name__ == "__main__": seed()

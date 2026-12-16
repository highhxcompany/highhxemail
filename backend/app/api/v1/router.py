from fastapi import APIRouter

from app.api.v1 import account, admin, auth, billing, deliverability, domain_reputation, gmail, mailboxes, statistics, templates, webhooks, workspaces

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(gmail.router)
api_router.include_router(mailboxes.router)
api_router.include_router(workspaces.router)
api_router.include_router(statistics.router)
api_router.include_router(templates.router)
api_router.include_router(billing.router)
api_router.include_router(deliverability.router)
api_router.include_router(domain_reputation.router)
api_router.include_router(webhooks.router)
api_router.include_router(account.router)
api_router.include_router(admin.router)

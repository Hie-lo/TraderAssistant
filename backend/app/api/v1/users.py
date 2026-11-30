from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.security import AuthenticatedUser
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel

router = APIRouter(prefix="/users", tags=["Users"])


class AcceptTosResponseSchema(CamelModel):
    success: bool
    has_accepted_tos: bool
    tos_accepted_at: str


@router.post("/accept-tos", response_model=AcceptTosResponseSchema)
async def accept_terms_of_service(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Records user acceptance of Legal Terms of Service & Disclaimer in the database."""
    repo = UserRepository(db)
    db_user = await repo.get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )
    accepted_at = datetime.now(timezone.utc)
    db_user.has_accepted_tos = True
    db_user.tos_accepted_at = accepted_at
    await db.commit()
    await db.refresh(db_user)

    return AcceptTosResponseSchema(
        success=True,
        has_accepted_tos=True,
        tos_accepted_at=accepted_at.isoformat(),
    )

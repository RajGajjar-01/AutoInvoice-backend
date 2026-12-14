import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pydantic import ValidationError
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core import security
from app.core.config import settings
from app.core.db import async_engine
from app.models import User
from app.repositories.company_settings_repository import CompanySettingsRepository
from app.repositories.customer_repository import CustomerRepository
from app.repositories.document_number_repository import DocumentNumberRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.repositories.invoice_template_repository import InvoiceTemplateRepository
from app.repositories.item_repository import ItemRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.table_repository import TableRepository
from app.repositories.user_repository import UserRepository
from app.schemas import TokenPayload
from app.services.company_settings_service import CompanySettingsService
from app.services.customer_service import CustomerService
from app.services.invoice_pdf_service import InvoicePDFService
from app.services.invoice_service import InvoiceService
from app.services.invoice_template_service import InvoiceTemplateService
from app.services.item_service import ItemService
from app.services.notification_service import NotificationService
from app.services.table_service import TableService
from app.services.user_service import UserService
from app.services.whatsapp_service import WhatsAppService

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login",
    auto_error=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSession(async_engine) as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_db)]


def get_token_from_auth_header_or_cookie(
    authorization: Annotated[str | None, Depends(reusable_oauth2)] = None,
    access_token: Annotated[str | None, Cookie()] = None,
) -> str:
    # Explicit Authorization header wins over an ambient cookie.
    token = authorization or access_token
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return token


TokenDep = Annotated[str, Depends(get_token_from_auth_header_or_cookie)]


async def get_current_user(session: SessionDep, token: TokenDep) -> User:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
    except (InvalidTokenError, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )

    if token_data.sub is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid token: missing subject",
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid token type",
        )

    try:
        user_uuid = uuid.UUID(token_data.sub)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid user ID format",
        )

    user = await session.get(User, user_uuid)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    if payload.get("ver", 0) != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session revoked"
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True)
class Principal:
    """Identity + authorization claims read straight off the access token.

    No DB lookup. Use this for routes that only need `.id` for ownership
    checks or `.is_superuser` for access control. Routes that need real,
    possibly-stale-if-cached user fields (email verification state at the
    moment of the request, Google tokens, etc.) should depend on CurrentUser
    instead.
    """

    id: uuid.UUID
    email: str
    is_superuser: bool
    is_verified: bool


async def get_current_principal(token: TokenDep) -> Principal:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid token type",
        )

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid token: missing subject",
        )

    try:
        user_id = uuid.UUID(sub)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid user ID format",
        )

    email = payload.get("email")
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid token: missing claims",
        )

    return Principal(
        id=user_id,
        email=email,
        is_superuser=bool(payload.get("is_superuser", False)),
        is_verified=bool(payload.get("is_verified", False)),
    )


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


def get_current_active_superuser(principal: CurrentPrincipal) -> Principal:
    if not principal.is_superuser:
        raise HTTPException(
            status_code=403, detail="The user doesn't have enough privileges"
        )
    return principal


SuperUserDep = Annotated[Principal, Depends(get_current_active_superuser)]


def get_user_service(session: SessionDep) -> UserService:
    return UserService(UserRepository(session))


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_item_service(session: SessionDep) -> ItemService:
    return ItemService(ItemRepository(session))


ItemServiceDep = Annotated[ItemService, Depends(get_item_service)]


def get_customer_service(session: SessionDep) -> CustomerService:
    return CustomerService(CustomerRepository(session))


CustomerServiceDep = Annotated[CustomerService, Depends(get_customer_service)]


def get_notification_service(session: SessionDep) -> NotificationService:
    return NotificationService(NotificationRepository(session))


NotificationServiceDep = Annotated[
    NotificationService, Depends(get_notification_service)
]


def get_company_settings_service(session: SessionDep) -> CompanySettingsService:
    return CompanySettingsService(CompanySettingsRepository(session))


CompanySettingsServiceDep = Annotated[
    CompanySettingsService, Depends(get_company_settings_service)
]


def get_table_service(session: SessionDep) -> TableService:
    return TableService(TableRepository(session))


TableServiceDep = Annotated[TableService, Depends(get_table_service)]


def get_invoice_template_service(session: SessionDep) -> InvoiceTemplateService:
    return InvoiceTemplateService(InvoiceTemplateRepository(session))


InvoiceTemplateServiceDep = Annotated[
    InvoiceTemplateService, Depends(get_invoice_template_service)
]


def get_invoice_service(session: SessionDep) -> InvoiceService:
    return InvoiceService(
        InvoiceRepository(session),
        CustomerRepository(session),
        DocumentNumberRepository(session),
    )


InvoiceServiceDep = Annotated[InvoiceService, Depends(get_invoice_service)]


def get_invoice_pdf_service() -> InvoicePDFService:
    return InvoicePDFService()


InvoicePDFServiceDep = Annotated[InvoicePDFService, Depends(get_invoice_pdf_service)]


def get_whatsapp_service() -> WhatsAppService:
    return WhatsAppService()


WhatsAppServiceDep = Annotated[WhatsAppService, Depends(get_whatsapp_service)]

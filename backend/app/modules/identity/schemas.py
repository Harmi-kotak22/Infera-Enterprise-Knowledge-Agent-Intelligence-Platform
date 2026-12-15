import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Role = Literal["ADMIN", "MEMBER"]
NonBlankName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: NonBlankName


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthStatusRead(BaseModel):
    email_verified: bool


class ProfileUpdate(BaseModel):
    display_name: NonBlankName


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    created_at: datetime


class ActiveOrganizationRead(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: Role


class UserCapabilitiesRead(BaseModel):
    is_platform_admin: bool
    organizations: list[ActiveOrganizationRead]


class OrganizationCreate(BaseModel):
    name: NonBlankName
    slug: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )


class OrganizationUpdate(BaseModel):
    name: NonBlankName | None = None
    slug: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )

    @model_validator(mode="after")
    def require_update_field(self) -> "OrganizationUpdate":
        if self.name is None and self.slug is None:
            raise ValueError("At least one field must be provided")
        return self


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime


class MembershipCreate(BaseModel):
    profile_id: uuid.UUID


class MembershipUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def require_update_field(self) -> "MembershipUpdate":
        if self.role is None and self.is_active is None:
            raise ValueError("At least one field must be provided")
        return self


class MemberProfileRead(BaseModel):
    id: uuid.UUID
    display_name: str


class MembershipRead(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    role: Role
    is_active: bool
    created_at: datetime
    profile: MemberProfileRead


RegistrationStatus = Literal["PENDING", "APPROVED", "REJECTED"]
InvitationStatus = Literal["PENDING", "ACCEPTED", "REVOKED", "EXPIRED"]
DomainName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)
]


class OrganizationRegistrationCreate(BaseModel):
    organization_name: NonBlankName
    organization_domain: DomainName
    organization_website: AnyHttpUrl | None = None

    @field_validator("organization_domain")
    @classmethod
    def normalize_domain(cls, value: str) -> str:
        domain = value.rstrip(".").casefold()
        try:
            domain = domain.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError("Enter a valid organization domain") from exc
        labels = domain.split(".")
        if (
            len(domain) > 253
            or len(labels) < 2
            or any(
                not label
                or len(label) > 63
                or label.startswith("-")
                or label.endswith("-")
                or not all(char.isalnum() or char == "-" for char in label)
                for label in labels
            )
            or not labels[-1].isalpha()
            or len(labels[-1]) < 2
        ):
            raise ValueError("Enter a valid organization domain")
        return domain


class OrganizationRegistrationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    requested_by: uuid.UUID
    organization_name: str
    organization_domain: str
    organization_website: str | None
    status: RegistrationStatus
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    rejection_reason: str | None
    approved_organization_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class OrganizationApprovalRequest(BaseModel):
    organization_slug: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )


class OrganizationRejectionRequest(BaseModel):
    rejection_reason: Annotated[
        str | None, StringConstraints(strip_whitespace=True, max_length=2000)
    ] = None


class OrganizationInvitationCreate(BaseModel):
    email: EmailStr
    role: Role = "MEMBER"


class OrganizationInvitationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    email: EmailStr
    role: Role
    invited_by: uuid.UUID
    status: InvitationStatus
    expires_at: datetime
    accepted_at: datetime | None
    accepted_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class OrganizationInvitationCreated(OrganizationInvitationRead):
    invitation_url: str


class InvitationTokenRequest(BaseModel):
    token: Annotated[str, StringConstraints(min_length=20, max_length=256)]


class InvitationValidationRead(BaseModel):
    organization_name: str
    expires_at: datetime


class InvitationAcceptanceRead(BaseModel):
    membership: MembershipRead
    organization_name: str

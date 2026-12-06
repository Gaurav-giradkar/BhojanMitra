"""Model registry imported by Alembic. Domain modules register their models here as they are built."""

from app.db.base import Base
from app.db.idempotency import IdempotencyRecord
from app.modules.allocations.models import (
    Allocation,
    AllocationEvent,
    AllocationItemReservation,
    DonorNgoConnection,
    FoodCategoryCompatibility,
    NgoFoodRequest,
    ReceivingCapacityWindow,
)
from app.modules.audit.models import AuditLog
from app.modules.donations.models import (
    Donation,
    DonationEvent,
    DonationItem,
    EligibilityPolicy,
    EligibilityReviewEvent,
    EligibilityRuleResult,
    FoodCategory,
    FoodEligibilityCheck,
    MeasurementUnit,
    MediaAsset,
)
from app.modules.logistics.models import (
    Distribution,
    DistributionItem,
    HandoverOtp,
    Incident,
    InventoryLot,
    InventoryMovement,
    PickupTask,
    ReceiptItem,
    TaskEvent,
)
from app.modules.notifications.models import Notification
from app.modules.organizations.models import Organization, OrganizationMembership, OrganizationVerificationEvent
from app.modules.users.models import PlatformAdmin, User
from app.modules.volunteers.models import VolunteerProfile

__all__ = [
    "Allocation",
    "AllocationEvent",
    "AllocationItemReservation",
    "AuditLog",
    "Base",
    "Distribution",
    "DistributionItem",
    "Donation",
    "DonationEvent",
    "DonationItem",
    "DonorNgoConnection",
    "EligibilityPolicy",
    "EligibilityReviewEvent",
    "EligibilityRuleResult",
    "FoodCategory",
    "FoodCategoryCompatibility",
    "FoodEligibilityCheck",
    "HandoverOtp",
    "IdempotencyRecord",
    "Incident",
    "InventoryLot",
    "InventoryMovement",
    "MeasurementUnit",
    "MediaAsset",
    "NgoFoodRequest",
    "Notification",
    "Organization",
    "OrganizationMembership",
    "OrganizationVerificationEvent",
    "PickupTask",
    "PlatformAdmin",
    "ReceiptItem",
    "ReceivingCapacityWindow",
    "TaskEvent",
    "User",
    "VolunteerProfile",
]

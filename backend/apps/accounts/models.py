from uuid import uuid4

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from django.utils.crypto import salted_hmac


class Role(models.TextChoices):
    PLAYER = "PLAYER", "Player"
    OWNER = "OWNER", "Owner"
    ADMIN = "ADMIN", "Admin"
    ORGANIZER = "ORGANIZER", "Organizer"


class OwnerStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    REVISION_REQUIRED = "REVISION_REQUIRED", "Revision required"


class UserManager(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        return super().normalize_email(email).strip().lower()

    def create_user(self, email, password=None, **fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email), **fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **fields):
        fields.setdefault("role", Role.ADMIN)
        fields.setdefault("is_staff", True)
        fields.setdefault("is_superuser", True)
        if fields["role"] != Role.ADMIN or not fields["is_staff"] or not fields["is_superuser"]:
            raise ValueError("A superuser must be an admin with staff and superuser permissions.")
        return self.create_user(email, password, **fields)


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    username = None
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=80)
    city = models.ForeignKey("facilities.City", null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=9, choices=Role, default=Role.PLAYER)
    # A status means the account holds that role, in addition to `role`. APPROVED unlocks it.
    owner_status = models.CharField(max_length=17, choices=OwnerStatus, null=True, blank=True)
    organizer_status = models.CharField(max_length=17, choices=OwnerStatus, null=True, blank=True)

    auth_epoch = models.PositiveIntegerField(default=0)
    owner_review_reason = models.CharField(max_length=500, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]
    objects = UserManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="unique_case_insensitive_email"),
            models.CheckConstraint(
                condition=(
                    models.Q(role=Role.OWNER, owner_status__in=OwnerStatus.values, owner_status__isnull=False)
                    | models.Q(role__in=[Role.PLAYER, Role.ORGANIZER])
                    | models.Q(role=Role.ADMIN, owner_status__isnull=True, organizer_status__isnull=True)
                ),
                name="valid_account_role_and_owner_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(role=Role.ADMIN, is_staff=True)
                    | models.Q(
                        role__in=[Role.PLAYER, Role.OWNER, Role.ORGANIZER], is_staff=False, is_superuser=False
                    )
                ),
                name="staff_and_superuser_require_admin_role",
            ),
        ]

    def _get_session_auth_hash(self, secret=None):
        original = super()._get_session_auth_hash(secret=secret)
        if not self.auth_epoch:
            return original
        return salted_hmac(
            "oyna.account.epoch", f"{original}:{self.auth_epoch}", secret=secret, algorithm="sha256"
        ).hexdigest()

    @property
    def is_venue_owner(self):
        return self.owner_status is not None

    @property
    def is_organizer(self):
        return self.organizer_status is not None or self.role == Role.ORGANIZER

    @property
    def is_verified(self):
        return OwnerStatus.APPROVED in (self.owner_status, self.organizer_status)

    def clean(self):
        super().clean()
        self.email = User.objects.normalize_email(self.email)


class AuthAttempt(models.Model):
    key = models.CharField(primary_key=True, max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    count = models.PositiveSmallIntegerField()


class CodePurpose(models.TextChoices):
    REGISTER = "REGISTER", "Registration"
    RESET = "RESET", "Password reset"


class EmailCode(models.Model):
    """A code waiting to be typed back. Holds only the code's hash, never the code."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    purpose = models.CharField(max_length=8, choices=CodePurpose)
    email = models.EmailField()
    # Registration: the form, with the password already hashed. Reset: which account.
    payload = models.JSONField(default=dict)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class Avatar(models.Model):
    """A profile picture. A new upload gets a new id, so its URL can be cached."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    user = models.OneToOneField(User, related_name="avatar_image", on_delete=models.CASCADE)
    content_type = models.CharField(max_length=20)
    data = models.BinaryField()

    @property
    def url(self):
        return f"/api/v1/auth/avatars/{self.pk}/"


def avatar_url(user_id):
    """The picture's address, or an empty string. Reads the id only, never the bytes."""
    avatar = Avatar.objects.only("pk").filter(user_id=user_id).first()
    return avatar.url if avatar else ""

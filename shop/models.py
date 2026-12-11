from decimal import Decimal
from pathlib import Path

from django.contrib.auth.models import User
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
from django.urls import reverse
from django.templatetags.static import static


class Category(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True)
    slug = models.SlugField(unique=True, blank=True)
    show_in_menu = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "Categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("shop:category_detail", args=[self.slug])


class Product(models.Model):
    GENDER_CHOICES = (
        ("homme", "Homme"),
        ("femme", "Femmes"),
        ("unisex", "Unisexe"),
    )

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="products")
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    catalog_image = models.CharField(
        max_length=255,
        blank=True,
        help_text="Image statique du catalogue (utilisee pour le catalogue de demonstration).",
    )
    short_description = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    is_featured = models.BooleanField(default=False)
    stock = models.PositiveIntegerField(default=0)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, default="unisex")
    payment_method = models.CharField(max_length=20, default="card")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("shop:product_detail", args=[self.slug])

    @property
    def display_image_url(self):
        if self.image:
            return self.image.url
        return static(self.catalog_image) if self.catalog_image else ""


class ProductVariant(models.Model):
    """A purchasable version of a product (colour, size, fragrance, edition…)."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    name = models.CharField(max_length=120, help_text="Ex. Noir / 100 ml / Édition limitée")
    sku = models.CharField(max_length=80, blank=True)
    price_adjustment = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    stock = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="categories/variants/", blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("product", "name"), name="unique_product_variant_name"),
        ]

    def __str__(self):
        return f"{self.product.title} — {self.name}"

    @property
    def price(self):
        return self.product.price + self.price_adjustment


class ProductMedia(models.Model):
    """Additional visual content shown in a product gallery."""

    IMAGE = "image"
    VIDEO = "video"
    MEDIA_TYPE_CHOICES = (
        (IMAGE, "Image"),
        (VIDEO, "Video"),
    )

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media_items")
    media_type = models.CharField(max_length=5, choices=MEDIA_TYPE_CHOICES, default=IMAGE)
    file = models.FileField(
        upload_to="products/media/%Y/%m/",
        blank=True,
        validators=[FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp", "gif", "mp4", "webm", "mov"])],
        help_text="Image : JPG, PNG, WEBP ou GIF. Video : MP4, WEBM ou MOV.",
    )
    static_path = models.CharField(
        max_length=255,
        blank=True,
        help_text="Chemin statique utilise pour le catalogue de demonstration.",
    )
    poster = models.ImageField(
        upload_to="products/media/posters/%Y/%m/",
        blank=True,
        help_text="Image d'aperçu facultative pour une video.",
    )
    alt_text = models.CharField(max_length=160, blank=True)
    caption = models.CharField(max_length=160, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "id")
        verbose_name = "media produit"
        verbose_name_plural = "medias produit"

    def __str__(self):
        return f"{self.product.title} - {self.get_media_type_display()}"

    @property
    def display_url(self):
        if self.file:
            return self.file.url
        return static(self.static_path) if self.static_path else ""

    def clean(self):
        super().clean()
        if not self.file:
            return
        extension = Path(self.file.name).suffix.lower().lstrip(".")
        allowed = {
            self.IMAGE: {"jpg", "jpeg", "png", "webp", "gif"},
            self.VIDEO: {"mp4", "webm", "mov"},
        }
        if extension and extension not in allowed[self.media_type]:
            raise ValidationError({"file": "Le type choisi ne correspond pas au format du fichier."})


class ProductReview(models.Model):
    """A customer review. Reviews are intentionally moderated before publication."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    name = models.CharField(max_length=100)
    email = models.EmailField()
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=1000)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("product", "email"), name="unique_product_review_email"),
        ]
        verbose_name = "avis client"
        verbose_name_plural = "avis clients"

    def __str__(self):
        return f"{self.product.title} - {self.rating}/5 par {self.name}"


class Order(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    email = models.EmailField()
    paid = models.BooleanField(default=False)

    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    reference = models.CharField(max_length=20, unique=True, blank=True)

    STATUS_PENDING = "pending"
    STATUS_PAID = "paid"
    STATUS_SHIPPED = "shipped"
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELED = "canceled"

    STATUS_CHOICES = [
        (STATUS_PENDING, "En attente de paiement"),
        (STATUS_PAID, "Payée"),
        (STATUS_SHIPPED, "Expédiée"),
        (STATUS_DELIVERED, "Livrée"),
        (STATUS_CANCELED, "Annulée"),
    ]

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    stripe_session_id = models.CharField(max_length=255, blank=True, default="")
    stripe_payment_intent = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["created_at"], name="shop_order_created_82bff6_idx"),
        ]

    def __str__(self):
        return self.reference or f"Commande #{self.id}"

    @property
    def total(self):
        items_total = sum((item.total for item in self.items.all()), Decimal("0.00"))
        return items_total + (self.shipping_fee or Decimal("0.00"))

    def save(self, *args, **kwargs):
        """Génère une référence du type KNS-2025-0001 au premier enregistrement."""
        creating = self.pk is None
        super().save(*args, **kwargs)

        if creating and not self.reference:
            year = timezone.now().year
            self.reference = f"KNS-{year}-{self.id:04d}"
            super().save(update_fields=["reference"])


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey("Product", on_delete=models.PROTECT)
    variant = models.ForeignKey(
        "ProductVariant", on_delete=models.SET_NULL, null=True, blank=True, related_name="order_items"
    )
    variant_label = models.CharField(max_length=120, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    @property
    def total(self):
        return self.price * self.quantity


class SiteVisit(models.Model):
    path = models.CharField(max_length=255)
    method = models.CharField(max_length=10, default="GET")
    status_code = models.PositiveSmallIntegerField(default=200)
    referrer = models.CharField(max_length=500, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["created_at"], name="shop_sitevi_created_9f2f09_idx"),
            models.Index(fields=["path"], name="shop_sitevi_path_3e63c4_idx"),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.path} ({self.created_at:%Y-%m-%d %H:%M})"


class NewsletterSubscriber(models.Model):
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.email


class AdminTwoFactorDevice(models.Model):
    """Encrypted TOTP credential required for every Django admin account."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_2fa")
    encrypted_secret = models.TextField(blank=True)
    is_confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"2FA admin - {self.user.get_username()}"


class AdminTwoFactorRecoveryCode(models.Model):
    device = models.ForeignKey(AdminTwoFactorDevice, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)


class AdminLoginAttempt(models.Model):
    username = models.CharField(max_length=150)
    ip_address = models.GenericIPAddressField()
    failures = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("username", "ip_address"), name="unique_admin_login_attempt"),
        ]

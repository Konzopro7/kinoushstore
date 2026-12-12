from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from .models import Category, Order, OrderItem, Product, ProductReview, ProductVariant, SiteVisit
from .middleware import SiteVisitMiddleware
class CartTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Cat")
        self.product = Product.objects.create(
            category=self.category,
            title="Produit",
            price=Decimal("12.34"),
            stock=10,
        )

    def test_add_to_cart_invalid_quantity_defaults_to_one(self):
        url = reverse("shop:add_to_cart", args=[self.product.id])
        self.client.post(url, {"quantity": "abc"})
        session = self.client.session
        self.assertIn(str(self.product.id), session.get("cart", {}))
        self.assertEqual(session["cart"][str(self.product.id)]["quantity"], 1)

    def test_remove_from_cart_requires_post(self):
        url = reverse("shop:remove_from_cart", args=[self.product.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)

        self.client.post(reverse("shop:add_to_cart", args=[self.product.id]), {"quantity": 1})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(str(self.product.id), self.client.session.get("cart", {}))

    def test_variant_is_stored_as_a_distinct_cart_line(self):
        variant = ProductVariant.objects.create(
            product=self.product, name="Noir · 100 ml", stock=4, price_adjustment=Decimal("5.00")
        )
        response = self.client.post(
            reverse("shop:add_to_cart", args=[self.product.id]), {"variant_id": variant.id, "quantity": 2}
        )
        self.assertRedirects(response, reverse("shop:cart_detail"))
        item = self.client.session["cart"][f"{self.product.id}:{variant.id}"]
        self.assertEqual(item["variant_name"], "Noir · 100 ml")
        self.assertEqual(item["price"], "17.34")

    def test_cart_removes_stale_product_without_an_error_page(self):
        session = self.client.session
        session["cart"] = {"999999": {"product_id": 999999, "quantity": 1, "price": "12.00"}}
        session.save()
        response = self.client.get(reverse("shop:cart_detail"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Panier vide")
        self.assertEqual(self.client.session["cart"], {})

    def test_add_to_cart_rejects_external_redirects(self):
        response = self.client.post(
            reverse("shop:add_to_cart", args=[self.product.id]),
            {"quantity": 1, "next": "https://untrusted.example/phishing"},
        )
        self.assertRedirects(response, reverse("shop:cart_detail"))

class ProductReviewTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Avis")
        self.product = Product.objects.create(
            category=category, title="Produit evalue", price=Decimal("35.00"), stock=2
        )

    def test_customer_review_is_submitted_for_moderation(self):
        response = self.client.post(
            reverse("shop:submit_product_review", args=[self.product.slug]),
            {
                "name": "Awa",
                "email": "awa@example.com",
                "rating": "5",
                "comment": "Tres belle selection et envoi soigne.",
            },
        )
        self.assertRedirects(response, f"{self.product.get_absolute_url()}#avis")
        review = ProductReview.objects.get(product=self.product)
        self.assertFalse(review.is_approved)
        self.assertEqual(review.rating, 5)

    def test_only_approved_reviews_appear_on_product_page(self):
        ProductReview.objects.create(
            product=self.product,
            name="Visible",
            email="visible@example.com",
            rating=4,
            comment="Un avis publie.",
            is_approved=True,
        )
        ProductReview.objects.create(
            product=self.product,
            name="Cache",
            email="hidden@example.com",
            rating=1,
            comment="Un avis en attente.",
        )
        response = self.client.get(self.product.get_absolute_url())
        self.assertContains(response, "Visible")
        self.assertNotContains(response, "Cache")
        self.assertContains(response, "4,0/5")


class StoreLanguageTests(TestCase):
    def test_customer_can_switch_to_arabic_with_rtl_layout(self):
        response = self.client.post(
            reverse("set_language"), {"language": "ar", "next": reverse("shop:home")}
        )
        self.assertRedirects(response, reverse("shop:home"))
        response = self.client.get(reverse("shop:home"))
        self.assertContains(response, 'lang="ar"')
        self.assertContains(response, 'dir="rtl"')
        self.assertContains(response, "الرئيسية")

    def test_language_picker_offers_all_storefront_languages(self):
        response = self.client.get(reverse("shop:home"))
        for language in ("Français", "English", "Español", "العربية"):
            self.assertContains(response, language)


class CatalogSeedTests(TestCase):
    def test_catalogue_product_uses_static_image_and_video_media(self):
        product = Product.objects.get(slug="kaftan-azur-majestueux")
        response = self.client.get(product.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/static/img/catalog/kaftan-azur-main.jpeg")
        self.assertContains(response, "/static/img/catalog/look-kaftan-azur-1.mp4")

    def test_robe_collection_is_grouped_under_womens_category(self):
        robe_slugs = {
            "kaftan-azur-majestueux",
            "kaftan-lime-eclat",
            "ensemble-zebra-signature",
            "ensemble-bordeaux-fleur",
            "ensemble-sable-noir",
        }
        products = Product.objects.filter(slug__in=robe_slugs)
        self.assertEqual(products.count(), len(robe_slugs))
        self.assertEqual(set(products.values_list("category__slug", flat=True)), {"femmes"})
        self.assertEqual(set(products.values_list("gender", flat=True)), {"femme"})

    def test_storefront_only_exposes_the_four_requested_categories(self):
        response = self.client.get(reverse("shop:product_list"))
        for name in ("Hommes", "Femmes", "Parfums", "Accessoires"):
            self.assertContains(response, name)
        for legacy_name in ("Robes Femme", "Mode Femme", "Mode Homme", "Beauté & Ongles"):
            self.assertNotContains(response, legacy_name)

    def test_henne_collection_is_an_accessory_product(self):
        product = Product.objects.get(slug="vernis-ykh-beauty")
        self.assertEqual(product.title, "Collection Henné YKH Signature")
        self.assertEqual(product.category.slug, "accessoires")

    def test_legacy_test_products_are_hidden_from_the_public_storefront(self):
        category = Category.objects.get(slug="accessoires")
        test_product = Product.objects.create(
            category=category, title="test4", price=Decimal("32.00"), stock=1
        )
        response = self.client.get(reverse("shop:product_list"))
        self.assertNotContains(response, "test4")
        self.assertEqual(self.client.get(test_product.get_absolute_url()).status_code, 404)


class StripeTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Cat")
        self.product = Product.objects.create(
            category=self.category,
            title="Produit",
            price=Decimal("10.00"),
            stock=10,
        )
        self.order = Order.objects.create(email="client@test.com", status=Order.STATUS_PENDING)
        OrderItem.objects.create(order=self.order, product=self.product, price=Decimal("10.00"), quantity=2)

    @patch("shop.views.stripe.PaymentIntent.create")
    def test_create_payment_intent(self, mock_create):
        mock_create.return_value = type(
            "Intent",
            (),
            {"id": "pi_test", "client_secret": "secret_test"},
        )()
        url = reverse("shop:create_payment_intent", args=[self.order.reference])

        session = self.client.session
        session["order_references"] = [self.order.reference]
        session.save()
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("clientSecret"), "secret_test")

    @override_settings(
        DEBUG=False,
        STRIPE_PAYMENT_ENABLED=False,
        STRIPE_LIVE_MODE=False,
        STRIPE_PUBLISHABLE_KEY="pk_test_example",
        STRIPE_SECRET_KEY="sk_test_example",
    )
    def test_test_keys_are_disabled_in_production(self):
        session = self.client.session
        session["order_references"] = [self.order.reference]
        session.save()
        response = self.client.post(
            reverse("shop:create_payment_intent", args=[self.order.reference])
        )
        self.assertEqual(response.status_code, 503)

    @patch("shop.views.stripe.PaymentIntent.create", side_effect=RuntimeError("internal secret"))
    def test_payment_errors_do_not_expose_internal_details(self, mock_create):
        session = self.client.session
        session["order_references"] = [self.order.reference]
        session.save()
        response = self.client.post(reverse("shop:create_payment_intent", args=[self.order.reference]))
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("internal secret", response.content.decode())
    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_test", STRIPE_SECRET_KEY="sk_test")
    @patch("shop.views.stripe.Webhook.construct_event")
    def test_stripe_webhook_marks_order_paid(self, mock_construct):
        mock_construct.return_value = {
            "type": "payment_intent.succeeded",
            "data": {
                "object": {
                    "id": "pi_test",
                    "metadata": {"order_reference": self.order.reference},
                }
            },
        }
        response = self.client.post(
            reverse("shop:stripe_webhook"),
            data="{}",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="sig_test",
        )
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertTrue(self.order.paid)
        self.assertEqual(self.order.status, Order.STATUS_PAID)

    def test_webhook_is_idempotent_for_stock(self):
        self.test_stripe_webhook_marks_order_paid()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)

        with patch("shop.views.stripe.Webhook.construct_event") as construct_event:
            construct_event.return_value = {
                "type": "payment_intent.succeeded",
                "data": {"object": {"id": "pi_test", "metadata": {"order_reference": self.order.reference}}},
            }
            self.client.post(
                reverse("shop:stripe_webhook"), data="{}", content_type="application/json",
                HTTP_STRIPE_SIGNATURE="sig_test",
            )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)

class CheckoutSecurityTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Sécurité")
        self.product = Product.objects.create(
            category=category, title="Produit sûr", price=Decimal("25.00"), stock=3
        )

    def test_checkout_uses_database_price_and_remembers_order(self):
        session = self.client.session
        session["cart"] = {
            str(self.product.pk): {"title": self.product.title, "price": "0.01", "quantity": 2}
        }
        session.save()
        response = self.client.post(reverse("shop:start_payment"), {
            "email": "client@example.com", "shipping_fee": "0.00"
        })
        order = Order.objects.get()
        self.assertRedirects(response, reverse("shop:payment_page", args=[order.reference]))
        self.assertEqual(order.items.get().price, Decimal("25.00"))
        self.assertIn(order.reference, self.client.session["order_references"])

    def test_checkout_rejects_quantity_above_stock(self):
        session = self.client.session
        session["cart"] = {str(self.product.pk): {"price": "25.00", "quantity": 4}}
        session.save()
        response = self.client.post(reverse("shop:start_payment"), {"email": "client@example.com"})
        self.assertRedirects(response, reverse("shop:checkout"), fetch_redirect_response=False)
        self.assertFalse(Order.objects.exists())

    def test_order_payment_page_is_private(self):
        order = Order.objects.create(email="private@example.com")
        response = self.client.get(reverse("shop:payment_page", args=[order.reference]))
        self.assertEqual(response.status_code, 404)

class AnalyticsPrivacyTests(TestCase):
    def test_visit_data_is_anonymized_and_expired_records_are_purged(self):
        self.assertEqual(SiteVisitMiddleware._sanitize_referrer("https://example.com/path?email=a@b.com"), "https://example.com/path")

        visit = SiteVisit.objects.create(path="/", ip_address="203.0.113.0")
        SiteVisit.objects.filter(pk=visit.pk).update(created_at=timezone.now() - timedelta(days=91))
        call_command("purge_site_visits", "--days", "90")
        self.assertFalse(SiteVisit.objects.filter(pk=visit.pk).exists())


class LegalPagesTests(TestCase):
    def test_legal_pages_are_available_and_linked_from_the_footer(self):
        for route_name in ("terms", "privacy", "cookie_policy"):
            response = self.client.get(reverse(f"shop:{route_name}"))
            self.assertEqual(response.status_code, 200)

        response = self.client.get(reverse("shop:home"))
        self.assertContains(response, reverse("shop:terms"))
        self.assertContains(response, reverse("shop:privacy"))
        self.assertContains(response, reverse("shop:cookie_policy"))
        self.assertContains(response, 'id="cookie-notice"')


class AdminTwoFactorTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "admin@example.com", "Admin!Password938")

    def test_admin_requires_totp_enrollment_before_login(self):
        response = self.client.post("/admin/login/", {"username": "admin", "password": "Admin!Password938"})
        self.assertRedirects(response, reverse("admin_2fa_setup"))

        from .admin_2fa import _decrypt, _totp
        from .models import AdminTwoFactorDevice

        device = AdminTwoFactorDevice.objects.get(user=self.admin)
        self.assertContains(self.client.get(reverse("admin_2fa_setup")), "data:image/png;base64,")
        response = self.client.post(reverse("admin_2fa_setup"), {"code": _totp(_decrypt(device.encrypted_secret))})
        self.assertRedirects(response, reverse("admin_2fa_recovery_codes"))
        response = self.client.post(reverse("admin_2fa_recovery_codes"))
        self.assertRedirects(response, reverse("admin:index"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.admin.pk)

    def test_admin_session_without_totp_marker_is_denied(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:index"))
        self.assertRedirects(response, "/admin/login/?next=/admin/")

    def test_public_customer_login_routes_are_not_exposed(self):
        self.assertEqual(self.client.get("/connexion/").status_code, 404)
        self.assertEqual(self.client.get("/inscription/").status_code, 404)

@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CONTACT_EMAIL="contact@example.com",
)
class ContactTests(TestCase):
    def test_contact_form_uses_dedicated_readable_controls(self):
        response = self.client.get(reverse("shop:contact"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="contact-field"', count=3)
        self.assertContains(response, 'class="contact-field contact-message"')
        self.assertContains(response, 'id="message-count"')
        self.assertContains(response, 'class="contact-submit"')

    def test_contact_sends_valid_message(self):
        response = self.client.post(reverse("shop:contact"), {
            "first_name": "Awa",
            "last_name": "Diallo",
            "email": "awa@example.com",
            "message": "Bonjour, je souhaite obtenir des informations.",
        })
        self.assertRedirects(response, reverse("shop:contact"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].reply_to, ["awa@example.com"])

    def test_contact_rejects_invalid_email(self):
        response = self.client.post(reverse("shop:contact"), {
            "first_name": "Awa",
            "last_name": "Diallo",
            "email": "adresse-invalide",
            "message": "Ceci est un message suffisamment long.",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [])
        self.assertContains(response, "adresse e-mail valide")

    def test_contact_honeypot_silently_rejects_spam(self):
        response = self.client.post(reverse("shop:contact"), {
            "first_name": "Robot",
            "last_name": "Spam",
            "email": "spam@example.com",
            "message": "Ceci est un message automatisé indésirable.",
            "website": "https://spam.example",
        })
        self.assertRedirects(response, reverse("shop:contact"))
        self.assertEqual(mail.outbox, [])

from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
import logging











import stripe





from django.conf import settings





from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.admin.views.decorators import staff_member_required
from django.db import IntegrityError
from django.db.models import Avg, Case, Count, IntegerField, Q, Value, When
from django.db.models.functions import TruncDate





from django.views.decorators.csrf import csrf_exempt





from django.http import HttpResponse
from django.core.mail import EmailMessage
from django.core.validators import validate_email
from django.core.exceptions import ValidationError





from django.shortcuts import render, get_object_or_404, redirect





from django.contrib import messages





from django.http import JsonResponse













from .models import (
    Category,
    NewsletterSubscriber,
    Order,
    OrderItem,
    Product,
    ProductReview,
    ProductVariant,
    SiteVisit,
)
from .services import authorize_order, create_order_from_cart, mark_order_paid, remember_order
from .admin_2fa import admin_2fa_required







from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)


def _safe_next_url(request, value, fallback):
    """Return a local redirect destination and reject untrusted external URLs."""
    if value and url_has_allowed_host_and_scheme(
        url=value,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return value
    return fallback


def _menu_categories():
    """Return the only categories exposed in the public storefront, in menu order."""
    return Category.objects.filter(slug__in=("hommes", "femmes", "parfums", "accessoires")).order_by(
        Case(
            When(slug="hommes", then=Value(0)),
            When(slug="femmes", then=Value(1)),
            When(slug="parfums", then=Value(2)),
            When(slug="accessoires", then=Value(3)),
            output_field=IntegerField(),
        )
    )


def _public_products():
    """Hide legacy test listings even if an archived order prevents deletion."""
    return Product.objects.exclude(title__istartswith="test").exclude(slug__istartswith="test")


def _parse_shipping_fee(value):
    try:
        fee = Decimal(str(value))
    except (TypeError, ValueError, ArithmeticError):
        return Decimal("0.00")
    allowed = {Decimal("0.00"), Decimal("10.00")}
    return fee if fee in allowed else Decimal("0.00")






















# -------------------------







# PAGES BOUTIQUE







# -------------------------















def home(request):







    categories = _menu_categories()







    return render(request, "shop/home.html", {"categories": categories})























def product_list(request, gender=None):

    products = _public_products().annotate(
        review_average=Avg("reviews__rating", filter=Q(reviews__is_approved=True)),
        review_count=Count("reviews", filter=Q(reviews__is_approved=True)),
    )

    if gender in ("homme", "femme"):
        if gender == "homme":
            products = products.filter(
                Q(gender__iexact="homme")
                | Q(gender__iexact="hommes")
                | Q(category__name__iexact="homme")
                | Q(category__name__iexact="hommes")
                | Q(category__slug__in=["homme", "hommes"])
            )
        else:
            products = products.filter(
                Q(gender__iexact="femme")
                | Q(gender__iexact="femmes")
                | Q(category__name__iexact="femme")
                | Q(category__name__iexact="femmes")
                | Q(category__slug__in=["femme", "femmes"])
            )

    search_query = request.GET.get("search", "").strip()
    if search_query:
        products = products.filter(
            Q(title__icontains=search_query)
            | Q(short_description__icontains=search_query)
            | Q(description__icontains=search_query)
        )

    categories = _menu_categories()

    return render(request, "shop/product_list.html", {
        "products": products,
        "categories": categories,
        "current_gender": gender,
        "search_query": search_query,
    })


def product_list_men(request):







    return product_list(request, gender="homme")























def product_list_women(request):







    return product_list(request, gender="femme")























def category_detail(request, slug):







    category = get_object_or_404(Category, slug=slug)







    products = category.products.exclude(title__istartswith="test").exclude(slug__istartswith="test").annotate(
        review_average=Avg("reviews__rating", filter=Q(reviews__is_approved=True)),
        review_count=Count("reviews", filter=Q(reviews__is_approved=True)),
    )







    categories = _menu_categories()







    return render(request, "shop/product_list.html", {







        "products": products,







        "categories": categories,







        "current_category": category,







    })























def product_detail(request, slug):







    product = get_object_or_404(
        _public_products().select_related("category")
        .prefetch_related("variants", "media_items")
        .annotate(
            review_average=Avg("reviews__rating", filter=Q(reviews__is_approved=True)),
            review_count=Count("reviews", filter=Q(reviews__is_approved=True)),
        ),
        slug=slug,
    )







    categories = _menu_categories()
    variants = [variant for variant in product.variants.all() if variant.is_active]
    related_products = (
        _public_products().select_related("category")
        .annotate(
            review_average=Avg("reviews__rating", filter=Q(reviews__is_approved=True)),
            review_count=Count("reviews", filter=Q(reviews__is_approved=True)),
        )
        .filter(category=product.category)
        .exclude(pk=product.pk)
        .order_by("-is_featured", "title")[:4]
    )







    return render(request, "shop/product_detail.html", {







        "product": product,







        "categories": categories,

        "variants": variants,

        "related_products": related_products,
        "media_items": [media for media in product.media_items.all() if media.is_active],
        "reviews": product.reviews.filter(is_approved=True)[:12],







    })


@require_POST
def submit_product_review(request, slug):
    """Accept a review, then leave publication to an administrator."""
    product = get_object_or_404(Product, slug=slug)
    if request.POST.get("website"):
        return redirect(product.get_absolute_url())

    name = request.POST.get("name", "").strip()
    email = request.POST.get("email", "").strip().lower()
    comment = request.POST.get("comment", "").strip()
    try:
        rating = int(request.POST.get("rating", "0"))
        validate_email(email)
    except (TypeError, ValueError, ValidationError):
        rating = 0

    if not name or not email or not comment or not 1 <= rating <= 5:
        messages.error(request, "Veuillez completer votre nom, votre e-mail, votre note et votre avis.")
        return redirect(f"{product.get_absolute_url()}#avis")

    try:
        ProductReview.objects.create(
            product=product,
            name=name[:100],
            email=email,
            rating=rating,
            comment=comment[:1000],
        )
    except IntegrityError:
        messages.info(request, "Un avis est deja en attente de validation pour cette adresse e-mail.")
    else:
        messages.success(request, "Merci ! Votre avis sera publie apres validation par notre equipe.")
    return redirect(f"{product.get_absolute_url()}#avis")























# -------------------------







# PANIER (SESSION)







# -------------------------















def _get_cart(session):







    cart = session.get("cart")







    if cart is None:







        cart = {}







        session["cart"] = cart







    return cart























def add_to_cart(request, product_id):







    if request.method != "POST":







        product = get_object_or_404(Product, id=product_id)







        return redirect("shop:product_detail", slug=product.slug)















    product = get_object_or_404(Product, id=product_id)

    if product.stock < 1:
        messages.error(request, "Ce produit est actuellement en rupture de stock.")
        return redirect("shop:product_detail", slug=product.slug)







    cart = _get_cart(request.session)















    try:





        qty = max(1, int(request.POST.get("quantity", 1)))





    except (TypeError, ValueError):





        qty = 1

    qty = min(qty, product.stock)





    pid = str(product.id)















    if pid in cart:







        cart[pid]["quantity"] += qty

        cart[pid]["quantity"] = min(cart[pid]["quantity"], product.stock)







    else:







        cart[pid] = {







            "title": product.title,







            "price": str(product.price),





            "quantity": qty,







            "image": product.image.url if product.image else "",







        }















    request.session.modified = True







    messages.success(request, f"{product.title} a été ajouté au panier.")















    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "shop:cart_detail"







    return redirect(next_url)























@require_POST





def remove_from_cart(request, product_id):





    cart = _get_cart(request.session)







    pid = str(product_id)







    if pid in cart:







        del cart[pid]







        request.session.modified = True







    return redirect("shop:cart_detail")























def cart_detail(request):







    cart = _get_cart(request.session)





    items = []





    total = Decimal("0.00")













    for pid, item in cart.items():







        price = Decimal(str(item["price"]))





        qty = int(item["quantity"])





        line_total = (price * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)





        total += line_total





        items.append({





            "product_id": pid,





            "title": item["title"],





            "price": price,





            "quantity": qty,





            "image": item["image"],





            "line_total": line_total,





        })













    return render(request, "shop/cart_detail.html", {







        "items": items,







        "total": total,







    })























# -------------------------







# CHECKOUT (INTERAC OU CARTE)







# -------------------------















def checkout(request):

    # Keep the historical POST endpoint safe; the template posts to start_payment.
    if request.method == "POST":
        return start_payment(request)







    cart = request.session.get("cart", {})







    if not cart:







        messages.error(request, "Votre panier est vide.")







        return redirect("shop:cart_detail")















    # Récap







    items = []







    total = Decimal("0.00")





    for pid, item in cart.items():





        price = Decimal(str(item["price"]))





        qty = int(item["quantity"])





        line_total = (price * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)





        total += line_total





        items.append({





            "title": item["title"],





            "quantity": qty,





            "price": price,





            "line_total": line_total,





        })













    shipping_default = Decimal("10.00")
    grand_total_default = (total + shipping_default).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    if request.method == "POST":







        email = request.POST.get("email", "").strip()







        first_name = request.POST.get("first_name", "").strip()







        last_name = request.POST.get("last_name", "").strip()







        address = request.POST.get("address", "").strip()





        city = request.POST.get("city", "").strip()





        phone = request.POST.get("phone", "").strip()
        shipping_fee = _parse_shipping_fee(request.POST.get("shipping_fee", "10.00"))
















        if not email:







            messages.error(request, "Veuillez entrer un email.")







            return redirect("shop:checkout")















        order = Order.objects.create(





            user=request.user if request.user.is_authenticated else None,





            email=email,





            first_name=first_name,





            last_name=last_name,





            address=address,





            city=city,





            phone=phone,
            shipping_fee=shipping_fee,





            status=Order.STATUS_PENDING,





        )













        for pid, item in cart.items():





            product = Product.objects.filter(id=int(pid)).first()





            if not product:





                continue





            OrderItem.objects.create(





                order=order,





                product=product,





                price=Decimal(str(item["price"])),





                quantity=int(item["quantity"]),





            )













        # IMPORTANT: on NE vide PAS le panier ici







        return redirect("shop:payment_page", reference=order.reference)















    return render(request, "shop/checkout.html", {
        "items": items,
        "total": total,
        "shipping_default": shipping_default,
        "grand_total_default": grand_total_default,
    })







































def order_success(request, reference):
    order = get_object_or_404(Order, reference=reference)
    if not authorize_order(request, order):
        return HttpResponse(status=404)







    return render(request, "shop/order_success.html", {"reference": reference})























# -------------------------







# SUIVI







# -------------------------















def order_tracking(request):





    order = None





    items = []





    subtotal = Decimal("0.00")
    shipping_fee = Decimal("0.00")
    total = Decimal("0.00")













    if request.method == "POST":







        reference = request.POST.get("reference", "").strip()







        email = request.POST.get("email", "").strip()















        if reference and email:







            order = Order.objects.filter(reference=reference, email=email).first()







            if not order:







                messages.error(request, "Commande introuvable. Vérifiez la référence et l'email.")







            else:







                qs = OrderItem.objects.select_related("product").filter(order=order)





                for it in qs:





                    line_total = (Decimal(str(it.price)) * int(it.quantity)).quantize(





                        Decimal("0.01"), rounding=ROUND_HALF_UP





                    )





                    subtotal += line_total





                    items.append({





                        "title": it.product.title,





                        "price": Decimal(str(it.price)),





                        "quantity": int(it.quantity),





                        "line_total": line_total,





                        "image": it.product.image.url if getattr(it.product, "image", None) else "",





                    })













                shipping_fee = Decimal(str(order.shipping_fee or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                total = (subtotal + shipping_fee).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return render(request, "shop/order_tracking.html", {







        "order": order,







        "items": items,
        "subtotal": subtotal,
        "shipping_fee": shipping_fee,







        "total": total,







    })























# -------------------------







@staff_member_required
def admin_traffic_dashboard(request):
    now = timezone.now()
    last_7 = now - timedelta(days=7)
    last_30 = now - timedelta(days=30)

    qs = SiteVisit.objects.all()

    total_visits = qs.count()
    visits_7d = qs.filter(created_at__gte=last_7).count()
    visits_30d = qs.filter(created_at__gte=last_30).count()
    unique_30d = (
        qs.filter(created_at__gte=last_30)
        .exclude(ip_address__isnull=True)
        .exclude(ip_address="")
        .values("ip_address")
        .distinct()
        .count()
    )

    top_pages = (
        qs.filter(created_at__gte=last_30)
        .values("path")
        .annotate(count=Count("id"))
        .order_by("-count")[:10]
    )
    top_referrers = (
        qs.filter(created_at__gte=last_30)
        .exclude(referrer="")
        .values("referrer")
        .annotate(count=Count("id"))
        .order_by("-count")[:10]
    )

    start_day = (now - timedelta(days=13)).date()
    day_counts = (
        qs.filter(created_at__date__gte=start_day)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(count=Count("id"))
        .order_by("day")
    )
    day_map = {row["day"]: row["count"] for row in day_counts}
    daily = [
        {"day": start_day + timedelta(days=i), "count": day_map.get(start_day + timedelta(days=i), 0)}
        for i in range(14)
    ]
    max_daily = max((row["count"] for row in daily), default=0)
    for row in daily:
        row["pct"] = 0 if max_daily == 0 else int((row["count"] / max_daily) * 100)

    recent_visits = qs.select_related("user")[:20]

    return render(request, "admin/traffic_dashboard.html", {
        "total_visits": total_visits,
        "visits_7d": visits_7d,
        "visits_30d": visits_30d,
        "unique_30d": unique_30d,
        "top_pages": top_pages,
        "top_referrers": top_referrers,
        "daily": daily,
        "max_daily": max_daily,
        "recent_visits": recent_visits,
    })


@admin_2fa_required
def admin_ga4_dashboard(request):
    """Interactive GA4-style ecommerce dashboard using first-party visit data."""
    try:
        days = int(request.GET.get("period", 30))
    except (TypeError, ValueError):
        days = 30
    days = days if days in (7, 30, 90) else 30

    now = timezone.now()
    start_day = (now - timedelta(days=days - 1)).date()
    start_at = timezone.make_aware(
        datetime.combine(start_day, time.min), timezone.get_current_timezone()
    )
    visits = SiteVisit.objects.filter(created_at__gte=start_at)
    unique_visitors = (
        visits.exclude(ip_address__isnull=True).exclude(ip_address="")
        .values("ip_address").distinct().count()
    )
    orders = Order.objects.filter(created_at__gte=start_at)
    paid_orders = list(orders.filter(paid=True).prefetch_related("items"))
    revenue = sum((order.total for order in paid_orders), Decimal("0.00"))
    conversion_rate = (len(paid_orders) / unique_visitors * 100) if unique_visitors else 0

    visit_rows = (
        visits.annotate(day=TruncDate("created_at")).values("day")
        .annotate(count=Count("id")).order_by("day")
    )
    order_rows = (
        orders.annotate(day=TruncDate("created_at")).values("day")
        .annotate(count=Count("id")).order_by("day")
    )
    visit_map = {row["day"]: row["count"] for row in visit_rows}
    order_map = {row["day"]: row["count"] for row in order_rows}
    daily = [
        {
            "day": start_day + timedelta(days=index),
            "visits": visit_map.get(start_day + timedelta(days=index), 0),
            "orders": order_map.get(start_day + timedelta(days=index), 0),
        }
        for index in range(days)
    ]
    chart_data = {
        "labels": [row["day"].strftime("%d %b") for row in daily],
        "visits": [row["visits"] for row in daily],
        "orders": [row["orders"] for row in daily],
    }
    top_pages = visits.values("path").annotate(count=Count("id")).order_by("-count")[:8]
    top_sources = (
        visits.exclude(referrer="").values("referrer").annotate(count=Count("id"))
        .order_by("-count")[:8]
    )
    recent_visits = visits.select_related("user")[:12]
    return render(request, "admin/traffic_dashboard.html", {
        "period": days,
        "period_start": start_day,
        "visit_count": visits.count(),
        "unique_visitors": unique_visitors,
        "paid_order_count": len(paid_orders),
        "revenue": revenue.quantize(Decimal("0.01")),
        "conversion_rate": round(conversion_rate, 2),
        "top_pages": top_pages,
        "top_sources": top_sources,
        "recent_visits": recent_visits,
        "chart_data": chart_data,
    })


# STRIPE







# -------------------------















@require_POST
def start_payment(request):
    cart = request.session.get("cart", {})
    if not cart:
        messages.error(request, "Votre panier est vide.")
        return redirect("shop:cart_detail")

    customer = {
        field: request.POST.get(field, "").strip()
        for field in ("email", "first_name", "last_name", "address", "city", "phone")
    }
    try:
        validate_email(customer["email"])
        order = create_order_from_cart(
            cart=cart,
            user=request.user,
            customer=customer,
            shipping_fee=_parse_shipping_fee(request.POST.get("shipping_fee", "10.00")),
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("shop:checkout")

    remember_order(request, order)
    return redirect("shop:payment_page", reference=order.reference)


def payment_page(request, reference):





    order = get_object_or_404(Order, reference=reference)
    if not authorize_order(request, order):
        return HttpResponse(status=404)





    items = []
    subtotal = Decimal("0.00")






    for it in OrderItem.objects.select_related("product").filter(order=order):
        line_total = (Decimal(str(it.price)) * int(it.quantity)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        subtotal += line_total
        items.append({
            "title": it.product.title,
            "quantity": it.quantity,
            "price": Decimal(str(it.price)),
            "line_total": line_total,
        })











    shipping_fee = Decimal(str(order.shipping_fee or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = (subtotal + shipping_fee).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return render(request, "shop/payment_page.html", {





        "order": order,





        "items": items,
        "subtotal": subtotal,
        "shipping_fee": shipping_fee,





        "total": total,
        "stripe_publishable_key": settings.STRIPE_PUBLISHABLE_KEY if settings.STRIPE_PAYMENT_ENABLED else "",
        "stripe_payment_enabled": settings.STRIPE_PAYMENT_ENABLED,





    })













































def payment_success(request):







    payment_intent_id = request.GET.get("payment_intent", "")















    if not payment_intent_id:







        messages.success(request, "Paiement en cours de confirmation.")







        return redirect("shop:home")















    stripe.api_key = settings.STRIPE_SECRET_KEY





    try:





        intent = stripe.PaymentIntent.retrieve(payment_intent_id)





    except Exception:





        messages.error(request, "Paiement non confirmé.")





        return redirect("shop:home")













    ref = (intent.metadata or {}).get("order_reference")







    if not ref:







        messages.success(request, "Paiement reçu.")







        return redirect("shop:home")















    order = Order.objects.filter(reference=ref).first()

    if order and not authorize_order(request, order):
        return HttpResponse(status=404)





    if order and intent.status == "succeeded":
        try:
            order = mark_order_paid(order_reference=ref, payment_intent=intent.id)
        except ValidationError:
            messages.error(request, "Stock insuffisant : veuillez contacter la boutique.")
            return redirect("shop:payment_page", reference=ref)





        if not order.paid or order.status != Order.STATUS_PAID:





            order.paid = True





            order.status = Order.STATUS_PAID





            order.paid_at = timezone.now()





            order.stripe_payment_intent = intent.id





            order.save(update_fields=["paid", "status", "paid_at", "stripe_payment_intent"])













        # panier vidé après paiement OK







        request.session["cart"] = {}







        request.session.modified = True















        return redirect("shop:order_success", reference=order.reference)















    messages.error(request, "Paiement non confirmé.")







    return redirect("shop:payment_page", reference=ref)























def payment_cancel(request):







    return render(request, "shop/payment_cancel.html")























@csrf_exempt







def stripe_webhook(request):





    stripe.api_key = settings.STRIPE_SECRET_KEY











    payload = request.body





    sig_header = request.META.get("HTTP_STRIPE_SIGNATURE", "")











    if not settings.STRIPE_WEBHOOK_SECRET:





        return HttpResponse(status=400)











    try:





        event = stripe.Webhook.construct_event(





            payload=payload,





            sig_header=sig_header,





            secret=settings.STRIPE_WEBHOOK_SECRET,





        )





    except Exception:





        return HttpResponse(status=400)











    if event["type"] == "payment_intent.succeeded":





        intent = event["data"]["object"]





        order_ref = (intent.get("metadata") or {}).get("order_reference")





        if order_ref:
            try:
                mark_order_paid(
                    order_reference=order_ref,
                    payment_intent=intent.get("id", "") or "",
                )
            except ValidationError:
                logger.exception("Stock insuffisant pour la commande %s", order_ref)
                return HttpResponse(status=409)





            order = Order.objects.filter(reference=order_ref).first()





            if order and order.status != Order.STATUS_PAID:





                order.status = Order.STATUS_PAID





                order.paid = True





                order.paid_at = timezone.now()





                order.stripe_payment_intent = intent.get("id", "") or ""





                order.save(update_fields=["status", "paid", "paid_at", "stripe_payment_intent"])





    elif event["type"] == "checkout.session.completed":





        session = event["data"]["object"]





        order_ref = session.get("metadata", {}).get("order_reference")





        payment_intent = session.get("payment_intent", "")











        if order_ref:
            try:
                mark_order_paid(
                    order_reference=order_ref,
                    payment_intent=payment_intent or "",
                )
            except ValidationError:
                logger.exception("Stock insuffisant pour la commande %s", order_ref)
                return HttpResponse(status=409)





            order = Order.objects.filter(reference=order_ref).first()





            if order and order.status != Order.STATUS_PAID:





                order.status = Order.STATUS_PAID





                order.paid = True





                order.paid_at = timezone.now()





                order.stripe_payment_intent = payment_intent or ""





                order.save(update_fields=["status", "paid", "paid_at", "stripe_payment_intent"])













    return HttpResponse(status=200)































@require_POST







def newsletter_subscribe(request):







    email = request.POST.get("email", "").strip().lower()







    if not email:







        messages.error(request, "Veuillez entrer un email.")







        return redirect(request.META.get("HTTP_REFERER", "shop:home"))















    obj, created = NewsletterSubscriber.objects.get_or_create(email=email)







    if created:







        messages.success(request, "Merci ! Vous êtes inscrit(e) à la newsletter.")







    else:







        messages.info(request, "Vous êtes déjà inscrit(e).")















    return redirect(request.META.get("HTTP_REFERER", "shop:home"))































@require_POST





def create_payment_intent(request, reference):





    order = get_object_or_404(Order, reference=reference)
    if not authorize_order(request, order):
        return JsonResponse({"error": "order not found"}, status=404)

    if not settings.STRIPE_PAYMENT_ENABLED:
        return JsonResponse(
            {"error": "Le paiement par carte est temporairement indisponible."},
            status=503,
        )











    if order.paid or order.status == Order.STATUS_PAID:





        return JsonResponse({"error": "order already paid"}, status=400)











    stripe.api_key = settings.STRIPE_SECRET_KEY





    amount_cents = int((Decimal(str(order.total)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))













    try:







        if order.stripe_payment_intent:







            intent = stripe.PaymentIntent.retrieve(order.stripe_payment_intent)







        else:







            intent = stripe.PaymentIntent.create(







                amount=amount_cents,







                currency=settings.STRIPE_CURRENCY,







                automatic_payment_methods={"enabled": True},







                metadata={"order_reference": order.reference},







                receipt_email=order.email,







            )







            order.stripe_payment_intent = intent.id







            order.save(update_fields=["stripe_payment_intent"])















        return JsonResponse({"clientSecret": intent.client_secret})















    except stripe.error.StripeError:







        logger.exception("Stripe payment intent request failed for order %s", order.reference)
        return JsonResponse(
            {"error": "Le service de paiement est temporairement indisponible."},
            status=502,
        )
    except Exception:
        logger.exception("Unexpected payment intent error for order %s", order.reference)
        return JsonResponse(
            {"error": "Une erreur technique est survenue. Veuillez réessayer."},
            status=500,
        )























def about(request):







    return render(request, "shop/about.html")















def faq(request):







    return render(request, "shop/faq.html")


def terms(request):
    return render(request, "shop/terms.html")


def privacy(request):
    return render(request, "shop/privacy.html")


def cookie_policy(request):
    return render(request, "shop/cookie_policy.html")


def seo_checklist(request):



    return render(request, "shop/seo_checklist.html")






















def indexnow_key(request, key):


    if not settings.INDEXNOW_KEY or key != settings.INDEXNOW_KEY:
        return HttpResponse(status=404)


    return HttpResponse(settings.INDEXNOW_KEY, content_type="text/plain")




def contact(request):

    client_email = (
        getattr(settings, "CONTACT_EMAIL", "")
        or settings.EMAIL_HOST_USER
        or "contact@kinoushstore.com"
    )
    client_phone = "+1 (819) 209-8271"
    form_data = {}

    if request.method == "POST":
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip()
        message = request.POST.get("message", "").strip()
        form_data = {
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "message": message,
        }

        if request.POST.get("website", "").strip():
            return redirect("shop:contact")
        if not all([first_name, last_name, email, message]):
            messages.error(request, "Veuillez remplir tous les champs.")
        elif len(first_name) > 100 or len(last_name) > 100 or len(message) > 3000:
            messages.error(request, "Un ou plusieurs champs dépassent la longueur autorisée.")
        elif len(message) < 10:
            messages.error(request, "Votre message doit contenir au moins 10 caractères.")
        else:
            try:
                validate_email(email)
            except ValidationError:
                messages.error(request, "Veuillez saisir une adresse e-mail valide.")
                return render(request, "shop/contact.html", {
                    "client_email": client_email,
                    "client_phone": client_phone,
                    "form_data": form_data,
                })

            subject = f"Nouveau message - {first_name} {last_name}"
            body = (
                f"Nom: {first_name} {last_name}\n"
                f"Email: {email}\n\n"
                f"Message:\n{message}\n"
            )
            try:
                from_email = settings.EMAIL_HOST_USER or settings.DEFAULT_FROM_EMAIL or client_email
                msg = EmailMessage(
                    subject=subject,
                    body=body,
                    from_email=from_email,
                    to=[client_email],
                    reply_to=[email],
                )
                msg.send(fail_silently=False)
                messages.success(request, "Merci ! Votre message a été envoyé.")
                return redirect("shop:contact")
            except Exception:
                logger.exception(
                    "Contact email failed for %s %s <%s>",
                    first_name,
                    last_name,
                    email,
                )
                messages.error(
                    request,
                    "Impossible d'envoyer le message pour le moment. Réessayez plus tard.",
                )

    return render(request, "shop/contact.html", {
        "client_email": client_email,
        "client_phone": client_phone,
        "form_data": form_data,
    })


# Cart v2: cart entries are keyed by product id, or "product_id:variant_id" for a model.
# Keeping the product id in every entry makes the session resilient to the old cart format.
def _cart_product_id(item_key, item):
    try:
        return int(item.get("product_id") or str(item_key).split(":", 1)[0])
    except (AttributeError, TypeError, ValueError):
        return None


def _cart_variant_id(item):
    try:
        value = item.get("variant_id")
        return int(value) if value not in (None, "") else None
    except (AttributeError, TypeError, ValueError):
        return None


def _cart_items_from_session(session):
    """Refresh session data from the catalogue and remove stale/malformed entries."""
    cart = _get_cart(session)
    product_ids = {
        product_id for key, item in cart.items()
        if isinstance(item, dict) and (product_id := _cart_product_id(key, item))
    }
    products = Product.objects.select_related("category").in_bulk(product_ids)
    variant_ids = {
        variant_id for item in cart.values() if isinstance(item, dict)
        if (variant_id := _cart_variant_id(item))
    }
    variants = ProductVariant.objects.filter(pk__in=variant_ids, is_active=True).select_related("product").in_bulk(variant_ids)

    items, cleaned_cart, total = [], {}, Decimal("0.00")
    for item_key, raw_item in list(cart.items()):
        if not isinstance(raw_item, dict):
            continue
        product_id = _cart_product_id(item_key, raw_item)
        product = products.get(product_id)
        if not product:
            continue

        variant = variants.get(_cart_variant_id(raw_item))
        if variant and variant.product_id != product.pk:
            continue
        try:
            quantity = max(1, int(raw_item.get("quantity", 1)))
        except (TypeError, ValueError):
            quantity = 1

        stock = variant.stock if variant else product.stock
        if stock < 1:
            continue
        quantity = min(quantity, stock)
        price = (variant.price if variant else product.price).quantize(Decimal("0.01"))
        canonical_key = f"{product.pk}:{variant.pk}" if variant else str(product.pk)
        # If an old duplicated entry exists, merge it rather than silently losing it.
        if canonical_key in cleaned_cart:
            quantity = min(stock, cleaned_cart[canonical_key]["quantity"] + quantity)
        image = variant.image.url if variant and variant.image else (product.image.url if product.image else "")
        entry = {
            "product_id": product.pk,
            "variant_id": variant.pk if variant else None,
            "variant_name": variant.name if variant else "",
            "title": product.title,
            "price": str(price),
            "quantity": quantity,
            "image": image,
        }
        cleaned_cart[canonical_key] = entry

    for item_key, item in cleaned_cart.items():
        price = Decimal(item["price"])
        line_total = (price * item["quantity"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total += line_total
        items.append({**item, "item_key": item_key, "line_total": line_total})

    if cart != cleaned_cart:
        session["cart"] = cleaned_cart
        session.modified = True
    return items, total


def add_to_cart(request, product_id):
    product = get_object_or_404(Product.objects.prefetch_related("variants"), id=product_id)
    if request.method != "POST":
        return redirect("shop:product_detail", slug=product.slug)

    variants = [variant for variant in product.variants.all() if variant.is_active]
    selected_variant = None
    if variants:
        try:
            selected_variant = next(
                variant for variant in variants if variant.pk == int(request.POST.get("variant_id", ""))
            )
        except (StopIteration, TypeError, ValueError):
            messages.error(request, "Choisissez un modèle avant de l’ajouter au panier.")
            return redirect("shop:product_detail", slug=product.slug)

    stock = selected_variant.stock if selected_variant else product.stock
    if stock < 1:
        messages.error(request, "Ce produit est actuellement en rupture de stock.")
        return redirect("shop:product_detail", slug=product.slug)
    try:
        quantity = max(1, int(request.POST.get("quantity", 1)))
    except (TypeError, ValueError):
        quantity = 1

    cart = _get_cart(request.session)
    item_key = f"{product.pk}:{selected_variant.pk}" if selected_variant else str(product.pk)
    current_quantity = int(cart.get(item_key, {}).get("quantity", 0) or 0)
    quantity = min(stock, current_quantity + quantity)
    price = selected_variant.price if selected_variant else product.price
    cart[item_key] = {
        "product_id": product.pk,
        "variant_id": selected_variant.pk if selected_variant else None,
        "variant_name": selected_variant.name if selected_variant else "",
        "title": product.title,
        "price": str(price.quantize(Decimal("0.01"))),
        "quantity": quantity,
        "image": (
            selected_variant.image.url if selected_variant and selected_variant.image
            else (product.image.url if product.image else "")
        ),
    }
    request.session.modified = True
    label = f"{product.title} — {selected_variant.name}" if selected_variant else product.title
    messages.success(request, f"{label} a été ajouté au panier.")
    return redirect(_safe_next_url(request, request.POST.get("next"), "shop:cart_detail"))


@require_POST
def update_cart_quantity(request, item_key):
    items, _ = _cart_items_from_session(request.session)
    item = next((entry for entry in items if entry["item_key"] == item_key), None)
    if not item:
        messages.info(request, "Cet article n’est plus dans votre panier.")
        return redirect("shop:cart_detail")
    try:
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        quantity = 1
    if quantity <= 0:
        request.session["cart"].pop(item_key, None)
        messages.success(request, "Article retiré du panier.")
    else:
        product = Product.objects.filter(pk=item["product_id"]).first()
        variant = ProductVariant.objects.filter(pk=item["variant_id"], product=product, is_active=True).first() if item["variant_id"] else None
        stock = variant.stock if variant else (product.stock if product else 0)
        if stock < 1:
            request.session["cart"].pop(item_key, None)
            messages.info(request, "Cet article n’est plus disponible et a été retiré du panier.")
        else:
            request.session["cart"][item_key]["quantity"] = min(quantity, stock)
            messages.success(request, "Quantité mise à jour.")
    request.session.modified = True
    return redirect("shop:cart_detail")


@require_POST
def remove_from_cart(request, item_key):
    cart = _get_cart(request.session)
    if cart.pop(str(item_key), None) is not None:
        request.session.modified = True
        messages.success(request, "Article retiré du panier.")
    return redirect("shop:cart_detail")


def cart_detail(request):
    items, total = _cart_items_from_session(request.session)
    cart_product_ids = [item["product_id"] for item in items]
    category_ids = Product.objects.filter(pk__in=cart_product_ids).values_list("category_id", flat=True)
    related_products = (
        Product.objects.select_related("category")
        .filter(Q(category_id__in=category_ids) | Q(is_featured=True))
        .exclude(pk__in=cart_product_ids)
        .order_by("-is_featured", "title")
        .distinct()[:4]
    )
    return render(request, "shop/cart_detail.html", {
        "items": items,
        "total": total,
        "related_products": related_products,
    })


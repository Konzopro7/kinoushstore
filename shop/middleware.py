import logging
import ipaddress
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from .models import SiteVisit

logger = logging.getLogger(__name__)


class SiteVisitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            if self._should_log(request, response):
                SiteVisit.objects.create(
                    path=(request.path or "")[:255],
                    method=(request.method or "GET")[:10],
                    status_code=response.status_code,
                    referrer=self._sanitize_referrer(request.META.get("HTTP_REFERER", "")),
                    user_agent=self._trim(request.META.get("HTTP_USER_AGENT", ""), 500),
                    ip_address=self._get_ip(request),
                    user=request.user if getattr(request, "user", None) and request.user.is_authenticated else None,
                )
        except Exception:
            logger.exception("Site visit logging failed.")
        return response

    def _should_log(self, request, response):
        if request.method not in ("GET", "HEAD"):
            return False
        path = request.path or ""
        if path in ("/favicon.ico", "/robots.txt"):
            return False
        if path.startswith(("/admin/", "/static/", "/media/")):
            return False
        content_type = response.get("Content-Type", "")
        if "text/html" not in content_type:
            return False
        if response.status_code >= 400:
            return False
        return True

    @staticmethod
    def _trim(value, max_len):
        if not value:
            return ""
        return value[:max_len]

    @classmethod
    def _sanitize_referrer(cls, value):
        """Keep attribution information without retaining query-string data."""
        if not value:
            return ""
        try:
            parts = urlsplit(value)
            value = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        except ValueError:
            return ""
        return cls._trim(value, 500)

    @staticmethod
    def _get_ip(request):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "") if getattr(
            settings, "TRUST_X_FORWARDED_FOR", False
        ) else ""
        if forwarded:
            candidate = forwarded.split(",")[0].strip()
        else:
            candidate = request.META.get("REMOTE_ADDR") or ""
        try:
            address = ipaddress.ip_address(candidate)
        except ValueError:
            return None
        prefix = 24 if address.version == 4 else 64
        return str(ipaddress.ip_network(f"{address}/{prefix}", strict=False).network_address)

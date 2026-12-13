"""
KPN Custom Middleware
=====================
"""
from django.http import HttpResponsePermanentRedirect


class ContentSecurityPolicyReportOnlyMiddleware:
    """§32 A-18: send a Content-Security-Policy in REPORT-ONLY mode.

    Report-only means browsers report violations but block nothing, so
    pages keep rendering exactly as before while KPN learns what a
    future enforcing policy must allow. The policy is conservative:
    same-origin by default, with the allowances the current templates
    already rely on (inline styles/scripts in the base layout, the
    Telegram login widget, and https images such as Cloudinary media).
    """

    POLICY = (
        "default-src 'self'; "
        # §56: Google Analytics 4 tag host allowed so a future
        # enforcing policy does not break measurement.
        "script-src 'self' 'unsafe-inline' https://telegram.org "
        "https://www.googletagmanager.com; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; "
        "font-src 'self' data:; "
        "connect-src 'self' https:; "
        "frame-src https://telegram.org; "
        "object-src 'none'; base-uri 'self'; form-action 'self'"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault(
            'Content-Security-Policy-Report-Only', self.POLICY)
        return response


class RemoveWWWMiddleware:
    """
    Permanently redirects any request with a 'www.' prefix to the
    non-www version. This ensures the Telegram Login Widget always
    loads correctly since BotFather only allows one domain per bot.

    e.g. https://www.kpn.com.ng/join/telegram/
      → https://kpn.com.ng/join/telegram/   (301 Permanent Redirect)
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host()

        if host.startswith('www.'):
            # Build the canonical URL without 'www.'
            non_www_host = host[4:]
            scheme = 'https' if request.is_secure() else 'http'
            canonical = f"{scheme}://{non_www_host}{request.get_full_path()}"
            return HttpResponsePermanentRedirect(canonical)

        return self.get_response(request)

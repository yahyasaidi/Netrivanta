class ContentSecurityPolicyMiddleware:
    """Add a Content-Security-Policy header to every successful response.

    The policy only allows scripts and styles from the same origin, which means:
    - No inline <script> or <style> blocks anywhere in the templates.
    - No third-party CDN scripts — Bootstrap and Chart.js are vendored locally
      precisely because of this restriction.
    - If an attacker manages to get malicious text into the database, the browser
      won't execute it as a script, so stored XSS is blocked at the browser level
      even before the application gets a chance to escape it.

    We skip the header on 5xx responses because Django's debug error page uses
    inline styles, and we don't want a broken debug experience during development.
    """

    POLICY = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
        "frame-ancestors 'none'"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Leave Django's error page alone — it has inline styles we can't control.
        if not (response.status_code >= 500):
            response.setdefault("Content-Security-Policy", self.POLICY)
        return response

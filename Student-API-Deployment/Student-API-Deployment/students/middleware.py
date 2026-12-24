import logging
from time import perf_counter

logger = logging.getLogger("students.api")


def api_request_logging(get_response):
    def middleware(request):
        if not request.path_info.startswith("/api/"):
            return get_response(request)

        start = perf_counter()
        response = get_response(request)
        elapsed_ms = (perf_counter() - start) * 1000
        match = request.resolver_match
        status = response.status_code
        level = logging.INFO
        if status >= 500:
            level = logging.ERROR
        elif status >= 400:
            level = logging.WARNING

        logger.log(
            level,
            "method=%s view=%s status=%d duration_ms=%.2f",
            request.method,
            match.view_name if match else "unresolved",
            status,
            elapsed_ms,
        )
        return response

    return middleware

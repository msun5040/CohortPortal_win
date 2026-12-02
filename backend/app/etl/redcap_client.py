"""Thin REDCap API client. Export only -- the portal never writes back."""
from __future__ import annotations

import requests

from app.config import settings
from app.mapping import get_mapping


class RedcapError(RuntimeError):
    pass


# requests verifies TLS by default, but "by default" is not a guarantee: a
# later edit could pass verify=False, or a plain-http URL could land in .env
# and drop TLS entirely without any error. Both are made explicit here.
VERIFY_TLS = True


def api_url() -> str:
    """The REDCap endpoint, refused unless it is https.

    An http:// endpoint would send the API token and every exported record in
    cleartext. There is no legitimate configuration where that is acceptable,
    so it fails closed rather than warning.
    """
    url = settings.redcap_api_url.strip()
    if not url.lower().startswith("https://"):
        raise RedcapError(
            f"REDCAP_API_URL must use https, got {url!r}. Anything else would send "
            f"the API token and exported records unencrypted."
        )
    return url


def safe_error(response) -> str:
    """A diagnosable message that cannot carry record data.

    REDCap signals most failures as {"error": "..."}, which is safe and
    genuinely useful. Anything else -- an HTML error page from a proxy, a
    truncated body, a partial record payload -- could contain patient data,
    and an exception message ends up in logs, tracebacks, and cron mail. So
    the body is only echoed when it parses as REDCap's own error envelope.
    """
    try:
        payload = response.json()
        if isinstance(payload, dict) and "error" in payload:
            return f"REDCap error ({response.status_code}): {str(payload['error'])[:300]}"
    except ValueError:
        pass
    return (
        f"REDCap returned {response.status_code} with an unrecognized "
        f"{len(response.content)}-byte body. The body is withheld because it "
        f"is not a REDCap error envelope and may contain record data."
    )


def export_records(
    fields: list[str] | None = None,
    records: list[str] | None = None,
    timeout: int = 120,
) -> list[dict]:
    """Flat export with dropdown labels resolved.

    Requests an explicit field allowlist, not whole forms. Default deny is
    the only safe posture here: a form carries everything on it, including
    unflagged accessions, free-text notes, and -- in at least one real
    project -- a descriptive field whose label pipes in the patient's MRNs
    and name. None of that can leak from a list the mapping never names.
    """
    if not settings.redcap_api_token:
        raise RedcapError(
            "REDCAP_API_TOKEN is not set. Put it in .env (never in code) or run "
            "the loader with --synthetic."
        )

    payload = {
        "token": settings.redcap_api_token,
        "content": "record",
        "format": "json",
        "type": "flat",
        "rawOrLabel": "label",
        "exportCheckboxLabel": "true",
        "returnFormat": "json",
    }
    wanted = fields or get_mapping().requested_fields()
    payload["fields[]"] = list(wanted)  # type: ignore[assignment]
    if records:
        payload["records[]"] = records  # type: ignore[assignment]

    response = requests.post(
        api_url(), data=payload, timeout=timeout, verify=VERIFY_TLS
    )
    if response.status_code != 200:
        raise RedcapError(safe_error(response))

    data = response.json()
    if isinstance(data, dict) and "error" in data:
        raise RedcapError(str(data["error"]))
    return data

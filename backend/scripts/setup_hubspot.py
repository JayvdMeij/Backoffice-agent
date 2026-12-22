"""Prepare a HubSpot account for the leads workflow. Safe to repeat.

Creates two custom properties, which Draftline uses to recognise what it made. The key
needs four scopes on top of what the workflow needs: read and write for the schemas of
companies and deals.

Usage, from backend/: uv run --env-file ../.env python scripts/setup_hubspot.py
"""

import sys

from draftline.core.config import get_settings
from draftline.workflows.leads.hubspot_client import HubSpotClient, HubSpotError


def main() -> None:
    """Check the key, create what is missing and say where new deals will start."""
    token = get_settings().hubspot_token
    if token is None:
        sys.exit("DRAFTLINE_HUBSPOT_TOKEN is not set. Put it in .env.")
    hubspot = HubSpotClient(token)
    try:
        made = hubspot.ensure_properties()
        stage = hubspot.first_stage()
    except HubSpotError as error:
        sys.exit(str(error))
    print(f"Created: {', '.join(made) or 'nothing, everything was there'}")
    print(f"New deals start in: {stage}")


if __name__ == "__main__":
    main()

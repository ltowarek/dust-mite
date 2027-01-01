"""What minting an AFK App token needs and gets, that the tests share."""

import json

from tests.car_key import CarKey

__test__ = False

REPOSITORY = "ltowarek/dust-mite"
MINTED = "ghs_minted"
INSTALLATION = ("api", f"repos/{REPOSITORY}/installation")
ACCESS_TOKENS = ("api", "--method", "POST", "app/installations/42/access_tokens")
TOKEN_ANSWERS: dict[tuple[str, ...], str] = {
    INSTALLATION: json.dumps({"id": 42}),
    ACCESS_TOKENS: json.dumps({"token": MINTED}),
}


def make_app_env(car_key: CarKey) -> dict[str, str]:
    """Return the settings that a token is minted from."""
    return {
        "GH_REPO": REPOSITORY,
        "AFK_APP_CLIENT_ID": "Iv23client",
        "AFK_APP_KEY_FILE": str(car_key.file),
    }

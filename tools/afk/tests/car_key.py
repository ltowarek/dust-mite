"""A throwaway AFK App private key, that the car agent session tests share."""

from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

__test__ = False


@dataclass(frozen=True)
class CarKey:
    """A throwaway App private key, written to a file, and its public half."""

    file: Path
    public: str


def make_car_key(folder: Path) -> CarKey:
    """Write a new App private key into `folder`; return it with its public half."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    file = folder / "afk-car.pem"
    file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return CarKey(file, public.decode())

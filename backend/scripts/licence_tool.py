"""Issue TeamFollowUP licences. Publisher side only: never shipped to a customer.

The private key lives OUTSIDE this repository (default ~/.tfu-licence/). Whoever
holds it can issue any licence: keep a backup of it somewhere safe, and never
commit it. The matching public key goes into app/licensing.py (PUBLIC_KEYS).

    python scripts/licence_tool.py keygen                 # once: create the key pair
    python scripts/licence_tool.py sign --customer "Client" --tribe "Paiement" --expires 2027-12-31
    python scripts/licence_tool.py sign --customer "Client" --tribe "Paiement" --no-expiry
    python scripts/licence_tool.py show <token>           # read a token (no check)

One licence per tribe, issued to its exact name. `sign` prints the token: the
customer's administrator pastes it in Administration > Licences.
"""
import argparse
import base64
import json
import pathlib
import sys
from datetime import date

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

DEFAULT_DIR = pathlib.Path.home() / ".tfu-licence"
PREFIX = "TFU2"


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def load_key(path=DEFAULT_DIR / "private.pem") -> Ed25519PrivateKey:
    return serialization.load_pem_private_key(pathlib.Path(path).read_bytes(), password=None)


def public_b64(key: Ed25519PrivateKey) -> str:
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                          serialization.PublicFormat.Raw)).decode()


def default_id(tribe: str) -> str:
    return f"L-{date.today():%Y%m%d}-{tribe[:16].upper().replace(' ', '')}"


def issue(key: Ed25519PrivateKey, customer: str, tribe: str, expires: str | None,
          grace: int = 30, lic_id: str | None = None) -> tuple[str, dict]:
    """The signed token and its payload (``expires`` None = no end date)."""
    if expires:
        date.fromisoformat(expires)
    tribe = " ".join((tribe or "").split())
    if not tribe:
        raise ValueError("Le nom de la tribe est obligatoire")
    payload = {"id": lic_id or default_id(tribe), "customer": customer, "tribe": tribe,
               "issued": date.today().isoformat(), "expires": expires, "grace_days": grace}
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{PREFIX}.{_b64e(body)}.{_b64e(key.sign(body))}", payload


def read(token: str, key: Ed25519PrivateKey | None = None) -> tuple[dict, bool | None]:
    """The payload of ``token`` and whether ``key`` signed it (None when no key)."""
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise ValueError("Ce n'est pas une licence TeamFollowUP (doit commencer par TFU2.)")
    body, sig = _b64d(parts[1]), _b64d(parts[2])
    ok = None
    if key is not None:
        try:
            key.public_key().verify(sig, body)
            ok = True
        except Exception:
            ok = False
    return json.loads(body), ok


def keygen(args) -> None:
    d = pathlib.Path(args.dir)
    priv_path = d / "private.pem"
    if priv_path.exists():
        sys.exit(f"{priv_path} existe deja : refus d'ecraser une cle qui a peut-etre signe des licences.")
    d.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    priv_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()))
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                         serialization.PublicFormat.Raw)).decode()
    (d / "public.txt").write_text(pub + "\n")
    print(f"Cle privee : {priv_path} (a sauvegarder, jamais dans le depot)")
    print(f"Cle publique (a mettre dans app/licensing.py, PUBLIC_KEYS) : {pub}")


def sign(args) -> None:
    if not args.expires and not args.no_expiry:
        sys.exit("Indiquez --expires AAAA-MM-JJ, ou --no-expiry pour une licence sans fin.")
    token, _ = issue(load_key(args.key), args.customer, args.tribe, args.expires, args.grace, args.id)
    print(token)


def show(args) -> None:
    parts = args.token.strip().split(".")
    body = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
    print(json.dumps(json.loads(body), ensure_ascii=False, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description="Licences TeamFollowUP (cote editeur)")
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="creer la paire de cles")
    k.add_argument("--dir", default=str(DEFAULT_DIR))
    k.set_defaults(fn=keygen)
    s = sub.add_parser("sign", help="emettre une licence")
    s.add_argument("--customer", required=True)
    s.add_argument("--tribe", required=True, help="nom exact de la tribe dans l'application")
    s.add_argument("--expires", help="date de fin AAAA-MM-JJ")
    s.add_argument("--no-expiry", action="store_true", help="licence sans date de fin")
    s.add_argument("--grace", type=int, default=30, help="jours de grace apres la fin (30)")
    s.add_argument("--id", help="identifiant de la licence (genere sinon)")
    s.add_argument("--key", default=str(DEFAULT_DIR / "private.pem"))
    s.set_defaults(fn=sign)
    r = sub.add_parser("show", help="afficher le contenu d'une licence")
    r.add_argument("token")
    r.set_defaults(fn=show)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()

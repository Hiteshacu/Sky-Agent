"""Signs a new version, so that the installed copies trust it (skyagent/updates.py).

Once, on your own PC:   python build_tools/release.py key
    makes a pair of keys. The public one goes into skyagent/update_keys.txt (commit it). The secret one is written into a file in
    your user folder: paste it on GitHub as the secret UPDATE_KEY, keep a copy in your password manager, delete the file.
    Whoever has it can put a program on every customer's PC. If it is lost, installed copies cannot be updated any more.
For every version (the workflow "Release" does it):   python build_tools/release.py sign <installer> <address of the installer> <notes.txt> <update.json>
    with the secret key in the environment variable UPDATE_KEY.
"""

import base64
import hashlib
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
KEYS = root / "skyagent" / "update_keys.txt"


def public(secret: Ed25519PrivateKey) -> str:
    return base64.b64encode(secret.public_key().public_bytes_raw()).decode()


def new_key() -> None:
    target = Path.home() / "sky-agent-update-key.txt"
    if target.exists():
        sys.exit(f"{target} is there already. Is that the key you use? Then you need no new one.")
    secret = Ed25519PrivateKey.generate()
    target.write_text(base64.b64encode(secret.private_bytes_raw()).decode() + "\n", encoding="utf-8")
    target.chmod(0o600)
    with KEYS.open("a", encoding="utf-8", newline="\n") as file:
        file.write(public(secret) + "\n")
    print(f"The secret key is in {target}\n1. On GitHub: Settings, Secrets and variables, Actions, New repository secret, name UPDATE_KEY, and paste it."
          f"\n2. Keep a copy in your password manager, then delete that file.\n3. Commit skyagent/update_keys.txt.")


def sign(installer: str, address: str, notes: str, target: str) -> None:
    from skyagent import product, updates

    try:
        secret = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ.get("UPDATE_KEY", "").strip(), validate=True))
    except ValueError:
        sys.exit("The secret UPDATE_KEY is missing or is no key. Make one: python build_tools/release.py key")
    if base64.b64decode(public(secret)) not in updates.keys():
        sys.exit("The secret key does not belong to skyagent/update_keys.txt: installed copies would refuse this version.")
    raw = Path(installer).read_bytes()
    told = {"app": product.NAME, "version": product.VERSION, "url": address, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "notes": Path(notes).read_text(encoding="utf-8").strip()}
    text = json.dumps(told, ensure_ascii=False)
    note = json.dumps({"signed": text, "signature": base64.b64encode(secret.sign(text.encode())).decode()}, ensure_ascii=False, indent=1)
    updates.read(note, updates.keys())  # as an installed copy reads it
    Path(target).write_text(note, encoding="utf-8")
    print(f"signed: {product.NAME} {product.VERSION}, {len(raw) / 1e6:.0f} MB")


if __name__ == "__main__":
    if sys.argv[1:] == ["key"]:
        new_key()
    elif len(sys.argv) == 6 and sys.argv[1] == "sign":
        sign(*sys.argv[2:])
    else:
        sys.exit(__doc__)

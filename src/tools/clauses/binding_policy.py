"""Load a private copy of the frozen protocol adapter for one reviewed Omnis revision."""
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path

HERE=Path(__file__).resolve().parent
READER="b3a1097d518e6769a7b8567a972c5988af26f7304babb4691dcf0d6b689508f3"
POLICY="e769c01a2f737ced535f64a092dffc84bdfd71cab0e6d11f5ec20f7ab54d8fbc"

def policy(image=HERE/"항목대조.obc"):
    source=HERE/"amount_guard.py"
    if sha256(source.read_bytes()).hexdigest()!=READER:
        raise ValueError("E_READER")
    # Separate globals for the two immutable versions. No process-wide switch.
    spec=spec_from_file_location("item_guard",source)
    reader=module_from_spec(spec)
    spec.loader.exec_module(reader)
    if sha256(source.read_bytes()).hexdigest()!=READER:
        raise ValueError("E_READER")
    reader.POLICY=POLICY
    reader.IMAGE=Path(image)
    reader.AmountGuard.amount_image=reader.IMAGE
    return reader

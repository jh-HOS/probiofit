"""Local evaluation record storage."""

import json
import os
from functools import cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from jsonschema import Draft202012Validator


@cache
def record_validator(filename: str) -> Draft202012Validator:
    here = Path(__file__).resolve()
    path = here.with_name(filename)
    if not path.is_file():  # Editable installs use the canonical repo schema.
        path = here.parents[2] / "schema" / filename
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def write_new_text(path: Path, content: str) -> None:
    """Publish a complete record without replacing an existing output file."""
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink()

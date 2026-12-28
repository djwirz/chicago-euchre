"""Write protocol.schema.json from the Pydantic models, the protocol's one definition.

uv run python scripts/protocol_schema.py          # rewrite the file
uv run python scripts/protocol_schema.py --check  # fail if it is out of date (CI)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import TypeAdapter

from chicago_euchre_server import messages as m

PATH = Path(__file__).resolve().parent.parent / "protocol.schema.json"


def schema() -> str:
    both = TypeAdapter(m.ClientMessageType | m.View | m.Rejected | m.Closing)
    return json.dumps(both.json_schema(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    text = schema()
    if "--check" in sys.argv:
        if not PATH.exists() or PATH.read_text() != text:
            print(
                "protocol.schema.json is out of date: run scripts/protocol_schema.py",
                file=sys.stderr,
            )
            return 1
        return 0
    PATH.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

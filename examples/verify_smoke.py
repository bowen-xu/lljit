from __future__ import annotations

import lljit


def main() -> int:
    result = lljit.verify_smoke()
    print(result.format())
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

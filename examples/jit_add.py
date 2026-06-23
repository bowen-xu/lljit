from __future__ import annotations

import ctypes

import lljit


IR = """
define i64 @add_i64(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  ret i64 %sum
}
"""


def main() -> int:
    with lljit.LLJIT() as jit:
        jit.add_ir("add_module", IR)
        add_i64 = jit.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
        result = add_i64(40, 2)
        print(f"add_i64(40, 2) = {result}")
        return 0 if result == 42 else 1


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from types import ModuleType
from unittest import TestCase
from unittest.mock import patch


def _load_setup_module() -> ModuleType:
    setup_path = Path(__file__).resolve().parents[1] / "setup.py"
    spec = importlib.util.spec_from_file_location("lljit_setup_for_tests", setup_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load setup module from {setup_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SetupConfigTests(TestCase):
    def test_cmake_define_args_forward_llvm_and_lld_environment(self) -> None:
        setup_module = _load_setup_module()

        with patch.dict(
            os.environ,
            {
                "LLVM_DIR": "/llvm/cmake",
                "lld_DIR": "/lld/lib/cmake/lld",
                "CMAKE_PREFIX_PATH": "/opt/lld;/opt/llvm",
                "LLJIT_LLD_ROOT": "/lld",
                "LLJIT_LLD_INCLUDE_DIR": "/lld/include",
                "LLJIT_LLD_LIBRARY_DIR": "/lld/lib",
                "LLJIT_LLD_COMMON_LIBRARY": "/lld/lib/liblldCommon.a",
                "LLJIT_LLD_MACHO_LIBRARY": "/lld/lib/liblldMachO.a",
            },
            clear=True,
        ):
            args = setup_module._cmake_define_args_from_env()

        self.assertEqual(
            args,
            [
                "-DLLVM_DIR=/llvm/cmake",
                "-Dlld_DIR=/lld/lib/cmake/lld",
                "-DCMAKE_PREFIX_PATH=/opt/lld;/opt/llvm",
                "-DLLJIT_LLD_ROOT=/lld",
                "-DLLJIT_LLD_INCLUDE_DIR=/lld/include",
                "-DLLJIT_LLD_LIBRARY_DIR=/lld/lib",
                "-DLLJIT_LLD_COMMON_LIBRARY=/lld/lib/liblldCommon.a",
                "-DLLJIT_LLD_MACHO_LIBRARY=/lld/lib/liblldMachO.a",
            ],
        )

    def test_cmake_define_args_ignore_empty_values(self) -> None:
        setup_module = _load_setup_module()

        with patch.dict(
            os.environ,
            {
                "LLVM_DIR": "",
                "lld_DIR": "",
                "CMAKE_PREFIX_PATH": "",
                "LLJIT_LLD_ROOT": "/lld",
                "LLJIT_LLD_INCLUDE_DIR": "",
            },
            clear=True,
        ):
            args = setup_module._cmake_define_args_from_env()

        self.assertEqual(args, ["-DLLJIT_LLD_ROOT=/lld"])

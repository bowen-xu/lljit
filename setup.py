from __future__ import annotations

import os
import shutil
import subprocess
import sysconfig
from pathlib import Path

from setuptools import Command, Extension, find_packages, setup
from setuptools.command.build_ext import build_ext
from setuptools.command.install import install as setuptools_install


def _read_package_version() -> str:
    version_file = Path(__file__).resolve().parent / "src" / "lljit" / "_version.py"
    namespace: dict[str, str] = {}
    exec(version_file.read_text(encoding="utf-8"), namespace)
    return namespace["__version__"]


def _cmake_define_args_from_env() -> list[str]:
    """Return CMake ``-D`` arguments for externally supplied LLVM/LLD paths."""

    args: list[str] = []
    for name in (
        "LLVM_DIR",
        "lld_DIR",
        "CMAKE_PREFIX_PATH",
        "LLJIT_LLD_ROOT",
        "LLJIT_LLD_INCLUDE_DIR",
        "LLJIT_LLD_LIBRARY_DIR",
        "LLJIT_LLD_COMMON_LIBRARY",
        "LLJIT_LLD_MACHO_LIBRARY",
    ):
        value = os.environ.get(name)
        if value:
            args.append(f"-D{name}={value}")
    return args


class CMakeExtension(Extension):
    def __init__(self, name: str) -> None:
        super().__init__(name, sources=[])


class CMakeBuild(build_ext):
    def copy_extensions_to_source(self) -> None:
        # The native artifact is a ctypes-loaded shared library, not a Python
        # extension module. build_extension already copies it to src/lljit.
        return None

    def build_extension(self, ext: Extension) -> None:
        source_dir = Path(__file__).resolve().parent
        build_temp = Path(self.build_temp).resolve()
        build_temp.mkdir(parents=True, exist_ok=True)

        config = "Debug" if self.debug else "Release"
        cmake_args = [
            f"-DCMAKE_BUILD_TYPE={config}",
        ]
        cmake_args.extend(_cmake_define_args_from_env())
        subprocess.check_call(["cmake", "-S", str(source_dir), "-B", str(build_temp), *cmake_args])
        subprocess.check_call(["cmake", "--build", str(build_temp), "--target", "lljit_native", "--config", config])
        if self._cy_support_runtime_sources_available(source_dir):
            subprocess.check_call(
                ["cmake", "--build", str(build_temp), "--target", "lljit_cy_support_runtime", "--config", config]
            )

        built_lib = self._find_built_library(build_temp)
        for destination in self._native_destinations():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(built_lib, destination)
            self._ad_hoc_sign_darwin_library(destination)
        built_archive = self._find_built_support_archive(build_temp, required=False)
        if built_archive is not None:
            for destination in self._support_archive_destinations():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(built_archive, destination)

    def _native_destinations(self) -> list[Path]:
        name = self._native_library_name()
        source_destination = Path(__file__).resolve().parent / "src" / "lljit" / name
        if self.inplace:
            return [source_destination]
        build_destination = Path(self.build_lib).resolve() / "lljit" / name
        return [source_destination, build_destination]

    def _support_archive_destinations(self) -> list[Path]:
        name = self._support_archive_name()
        source_destination = Path(__file__).resolve().parent / "src" / "lljit" / name
        if self.inplace:
            return [source_destination]
        build_destination = Path(self.build_lib).resolve() / "lljit" / name
        return [source_destination, build_destination]

    @staticmethod
    def _native_library_name() -> str:
        if os.name == "nt":
            return "lljit_native.dll"
        if os.uname().sysname == "Darwin":
            return "liblljit_native.dylib"
        return "liblljit_native.so"

    @staticmethod
    def _ad_hoc_sign_darwin_library(path: Path) -> None:
        if os.name == "nt" or os.uname().sysname != "Darwin":
            return
        codesign = shutil.which("codesign")
        if not codesign:
            return
        subprocess.check_call([codesign, "--force", "--sign", "-", str(path)])

    @staticmethod
    def _support_archive_name() -> str:
        if os.name == "nt":
            return "lljit_cy_support_runtime.lib"
        return "liblljit_cy_support_runtime.a"

    @staticmethod
    def _find_built_library(build_temp: Path) -> Path:
        candidates = list(build_temp.glob("**/liblljit_native.*")) + list(build_temp.glob("**/lljit_native.dll"))
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        raise RuntimeError(f"could not find built lljit native library under {build_temp}")

    @classmethod
    def _find_built_support_archive(cls, build_temp: Path, *, required: bool) -> Path | None:
        candidates = list(build_temp.glob(f"**/{cls._support_archive_name()}"))
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        if required:
            raise RuntimeError(f"could not find built Cy support runtime archive under {build_temp}")
        return None

    @staticmethod
    def _cy_support_runtime_sources_available(source_dir: Path) -> bool:
        return (source_dir.parent / "support" / "basic_types.cpp").exists()


class DirectInstall(setuptools_install):
    description = "Build and install lljit into the current Python environment"

    def run(self) -> None:
        self.run_command("build_py")

        build_ext_cmd = self.get_finalized_command("build_ext")
        build_ext_cmd.inplace = False
        self.run_command("build_ext")

        self.run_command("egg_info")

        build_py_cmd = self.get_finalized_command("build_py")
        package_source = Path(build_py_cmd.build_lib).resolve() / "lljit"
        if not package_source.is_dir():
            raise RuntimeError(f"could not find built Python package at {package_source}")

        target_base = Path(self.install_lib or sysconfig.get_paths()["platlib"]).resolve()
        target_base.mkdir(parents=True, exist_ok=True)

        target_package = target_base / "lljit"
        if target_package.exists():
            shutil.rmtree(target_package)
        shutil.copytree(package_source, target_package)

        egg_info_cmd = self.get_finalized_command("egg_info")
        egg_info_source = Path(egg_info_cmd.egg_info).resolve()
        target_egg_info = target_base / egg_info_source.name
        if target_egg_info.exists():
            if target_egg_info.is_dir():
                shutil.rmtree(target_egg_info)
            else:
                target_egg_info.unlink()
        shutil.copytree(egg_info_source, target_egg_info)

        print(f"installed lljit package to {target_package}")
        print(f"installed lljit metadata to {target_egg_info}")


class DirectUninstall(Command):
    description = "Uninstall lljit from the current Python environment"
    user_options: list[tuple[str, str | None, str]] = []

    def initialize_options(self) -> None:
        return None

    def finalize_options(self) -> None:
        return None

    def run(self) -> None:
        removed_any = False
        for site_packages in self._site_package_dirs():
            targets = [
                site_packages / "lljit",
                site_packages / "lljit.egg-info",
                *site_packages.glob("lljit-*.egg-info"),
                *site_packages.glob("lljit-*.dist-info"),
            ]
            for target in targets:
                if not target.exists():
                    continue
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                removed_any = True
                print(f"removed {target}")

        if not removed_any:
            checked = ", ".join(str(path) for path in self._site_package_dirs())
            print(f"lljit is not installed in current Python environment ({checked})")

    @staticmethod
    def _site_package_dirs() -> list[Path]:
        dirs: list[Path] = []
        paths = sysconfig.get_paths()
        for key in ("platlib", "purelib"):
            value = paths.get(key)
            if not value:
                continue
            path = Path(value).resolve()
            if path not in dirs:
                dirs.append(path)
        return dirs


def main() -> None:
    setup(
        name="lljit",
        version=_read_package_version(),
        description="Python bindings and runtime helpers for LLVM ORC LLJIT",
        package_dir={"": "src"},
        packages=find_packages(where="src"),
        package_data={
            "lljit": [
                "liblljit_native.*",
                "liblljit_cy_support_runtime.a",
                "lljit_cy_support_runtime.lib",
                "py.typed",
            ]
        },
        ext_modules=[CMakeExtension("lljit_native")],
        cmdclass={
            "build_ext": CMakeBuild,
            "install": DirectInstall,
            "uninstall": DirectUninstall,
        },
        python_requires=">=3.10",
    )


if __name__ == "__main__":
    main()

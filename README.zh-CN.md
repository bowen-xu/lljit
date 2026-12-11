> **语言 / Language**: [English](README.md) · **简体中文**

# lljit

`lljit` 是一个实验性 Python 包，通过窄小的原生 `extern "C"` ABI 与 Python `ctypes` 封装暴露 LLVM ORC LLJIT，主要作为 [Cy 编程语言](https://github.com/bowen-xu/cy-lang) 的 JIT 与原生 IR 后端。

## 特性

- 基于 LLVM ORC LLJIT 的窄小原生 `extern "C"` ABI
- 稳定的 Python 门面（`lljit.LLJIT`、`lljit.Library` 以及异常展开安全的 `EntryFunction` 封装）
- 类 ORC 命名空间（`lljit.orc`）与原生 LLVM IR 构造 API
- 用于挂载宿主符号和异常处理支持的运行时辅助接口
- 目标文件检查工具（符号、段、重定位与 unwind 元数据）

实现进度与架构说明见 [`docs/implementation-status.md`](docs/implementation-status.md) 和 [`docs/cy-lang-integration.md`](docs/cy-lang-integration.md)。

## 环境要求

- Python `>= 3.10`
- CMake 与 C++17 编译器
- 带 CMake 包配置文件（`LLVMConfig.cmake`）的 LLVM 安装

CMake 默认通过 `find_package(LLVM)` 查找 LLVM；若不在默认搜索路径，请设置 `LLVM_DIR`：

```bash
export LLVM_DIR=/path/to/llvm/lib/cmake/llvm
```

## 安装

以可编辑模式或标准 PEP 517 方式安装：

```bash
pip install -e . --no-build-isolation
```

或构建并安装 wheel：

```bash
python -m pip wheel . --no-build-isolation -w dist
python -m pip install dist/lljit-*.whl
```

冒烟验证：

```bash
python -c "from lljit.verify import verify_smoke; print(verify_smoke().format())"
python examples/jit_add.py
```

## 快速示例

```python
import ctypes
import lljit

ir = """
define i64 @add_i64(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  ret i64 %sum
}
"""

with lljit.LLJIT() as jit:
    lib = jit.create_library("math")
    lib.add_ir(ir)
    add_i64 = lib.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
    assert add_i64(40, 2) == 42
```

对于可能抛出/展开异常的入口，请使用 `EntryFunction` 而非直接经由裸 `ctypes` 调用：

```python
with lljit.LLJIT() as jit:
    jit.add_ir("math", ir)
    entry = jit.entry_function("add_i64", lljit.EntrySignature.i64_i64_i64())
    assert entry.call_or_raise(40, 2) == 42
```

## 运行测试

```bash
PYTHONPATH=src python -m pytest -q tests
```

## 开源许可

本项目采用 [MIT License](LICENSE) 开源。

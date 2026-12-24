# vcpkg 二进制缓存本机演练

设置 SKIAFACTORY_VCPKG_ROOT 或 VCPKG_ROOT 指向清单锁定的 vcpkg
安装。在 Linux x64 的 PATH 中准备 CMake、Ninja、ZIP 工具与 C++ 编译器，
然后运行本模块。

```sh
python3 -B -m unittest discover -s tests/cache/build -v
```

测试在仓库外生成两个只安装本项目头文件的 port，其中 outer 依赖
inner。配方显式禁用 registry，两个 port 都由本地 overlay 提供。
构建器复制已核验的工具和脚本，运行 vcpkg install 保存原生 ZIP。
封存后，从空树执行只读二进制恢复，再检查带传递依赖的安装库存及
原始 ZIP 字节。这个夹具覆盖构建和恢复流程，生产配方另行验收。

封存入口读取 vcpkg/status 和 vcpkg/info 的实际库存。逐个核对 ZIP
的 CONTROL、文件内容、文件类型和许可证，再将原始 ZIP 放入按 ABI
分桶的只读目录，同时生成缓存清单和依赖物料清单。缓存清单中的
sbom_sha256 绑定同目录 dependency-sbom.json 的精确字节。

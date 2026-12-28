# 独立归档与消费验证

用项目 Python 3.12 环境运行：

```sh
python3.12 -B -m unittest discover -s tests/packaging/archive -v
```

若设置 `SKIAFACTORY_PACKAGE_TEST_TOOLS` 指向包含 `clang`、`ar`、
`cmake` 和 `ninja` 路径的 JSON，测试会用相应工具真实生成两份静态库，
然后从独立移动后的归档编译、链接并运行随包消费工程。测试不联网。

## 生成与复核归档

```sh
python3.12 -B -m scripts.package assemble --source INPUT_ROOT --spec PACKAGE.json --output OUTPUT_ROOT
python3.12 -B -m scripts.package inspect OUTPUT_ROOT/skia-m148-e7c90ecca9-r4-linux-x64.tar.gz
```

`PACKAGE.json` 包含 `build_info`、`build_records`、`files` 和 `run_note`。
`build_info` 遵循仓库中的对应 schema。`build_records` 以目标 ID 为键，
至少提供构建入口返回的目标与 build 记录。组包器逐目标核对两者一致。
`files` 以包内路径为键，每项提供相对 `INPUT_ROOT` 的 `source` 路径和
`sha256`。输入根须提供许可、公共与传递头、库、每个目标的已规范化
args.gn，以及实际可以运行的随包样例。CMake 平台只提供样例的 main.cpp，
CMakeLists.txt 与导入目标从契约生成。Apple 多目标和浏览器包分别提供
Xcode 项目和浏览器的 build.sh 与 index.html。将设备环境、可观察到的例程
输出和特殊系统前置写在 `run_note` 中。

两个命令均输出基于实际归档字节的清单条目，包含包内构建记录摘要。
下游续写验证记录时，通过归档与元数据摘要关联该次候选。

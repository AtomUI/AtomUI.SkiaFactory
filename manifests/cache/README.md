# vcpkg 缓存配方锁

将配方固定在经过复核的提交。配方目录包含 vcpkg.json、
vcpkg-configuration.json、recipe.json 和声明的 overlay 目录。
registry 必须明确选择 Git 来源并锁定完整 reference 与 baseline；
宿主和目标 triplet 必须出现在已声明的 overlay-triplets 中。

| recipe.json 字段 | 值 |
| --- | --- |
| schema_version | 1 |
| recipe_commit | 配方完整提交 |
| host_triplet、target_triplet | 配方内的 triplet 名称 |
| compiler_sha256 | 实际选中编译器文件的 SHA-256 |
| tool_scripts_sha256 | 用 tree_digest 对已验证 vcpkg scripts 目录计算的摘要 |
| environment | 由目标工具探测确认的 sdk、toolset、crt、stdlib 及实际系统依赖版本 |
| system_dependencies | 依赖名映射到 system 或 vcpkg，明确来源 |
| variants | 变体名映射到选中的根 features |
| skia_source | 使用 Skia 或 Dawn 时记录完整 commit、milestone、archive_sha256、dawn_commit 和有序 patches |

environment 中的 system_dependencies 是由系统供应的依赖名到精确版本的映射。
执行者从真实工具探测收集环境，以独立 JSON 传给预检。不能用配方内的预期值
替代实测。CLI 的环境和编译器参数应指向同一构建实例选择的输入。
启用 Skia 或 Dawn 时传入 --skia-archive，预检核对归档字节与其中
DEPS 的 Dawn 修订。有序补丁列表的每项为相对 path 和 sha256。

```sh
python3 -B -m scripts.cache_recipe --recipe-root "$recipe_directory" \
  --tool-root "$vcpkg_directory" --variant regular \
  --environment "$observed_environment" --compiler "$target_compiler" --host linux-x64
```

预检输出共享 input_digest、变体及根 features。调用者将 profile、
选定 triplet 和 features 传给后续构建或恢复。最终包 ABI 仍由
vcpkg 生成，编译器追踪保持开启，triplet 及其同目录 CMake 配置不得设置 VCPKG_DISABLE_COMPILER_TRACKING。仓库和工具下载传输信息经各自阶段核验；
工具附件下载地址和消费方批准索引不进入此摘要。

本目录描述配方接口。最小受控配方由 tests/cache/recipe 中的测试
在仓库外生成。运行测试时通过 SKIAFACTORY_VCPKG_ROOT 或 VCPKG_ROOT 指定实际锁定的工具目录。生产缓存需以实际环境独立验收。

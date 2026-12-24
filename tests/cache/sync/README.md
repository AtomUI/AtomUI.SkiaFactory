# vcpkg 缓存发行与同步演练

在仓库根目录运行标准库测试入口。测试使用已安装的 JSON Schema
验证器和本地双变体夹具。

```sh
python3 -B -m unittest discover -s tests/cache/sync -v
```

发行维护者用 `scripts.cache_catalog.assemble` 传入仓库、完整配方提交、
构建器提交、平台、修订号及各变体的封存目录与冻结身份。函数返回
release-manifest.json 的内容和应原样附加的文件路径。一个完整 ABI 对应
一份原始 ZIP，每个变体分别带有自己的清单与物料清单。

消费者先取得批准索引，固定 repository、tag、profile、variant、
manifest_sha256 和 cache_manifest_sha256。调用 `tools.cache_sync.sync`
从 HTTPS 的仓库 releases/download 入口同步。只有选中的变体进入安装目录，
跨变体相同摘要的 ZIP 使用同一份已验证的本地下载。同步成功后返回目录，
用 `binary_sources` 生成 vcpkg 只读源。失败时保留原有缓存和活动指针。

完全离线时，调用者以 offline=True 以及 local_inputs 提供已锁定的本地工具、
脚本树、registry 对象树、辅助资产树和解析库存。发行清单必须登记相应的摘要。
离线预检会读取这些实际文件或目录并核对 SHA-256。所需附件也必须已进入
本地下载缓存。同步器不调用 vcpkg、不下载缺失的离线组件。

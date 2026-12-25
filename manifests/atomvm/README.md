# 同步 Skia 消费方的配方

Skia 消费方的 overlay port 维护补丁原件。首个产品基线锁定 Skia m148。受审的 `source.json` 和 `patches.lock.json` 一起纳入版本控制。调查基线、开发机工作区和通用 `manifests/skia.json` 均不能代替生产锁。

## 准备候选

在 SkiaFactory 根目录按[研发工具与候选复验](../../docs/developments/v1/reproduction.md)准备 Python 3.12 及 `schemas/requirements.txt` 的依赖。下例使用 POSIX shell，`py` 指向虚拟环境中的 Python，`work` 是两仓库以外的独立绝对路径，`revision` 是 Skia 消费方仓库中选定的完整提交号。仓库地址从[来源声明格式](../../schemas/atomvm/source.json)读取。

```sh
repository=$("$py" -B -c 'import json; print(json.load(open("schemas/atomvm/source.json"))["properties"]["repository"]["const"])')
"$py" -B -m scripts.atomvm_sync --update \
  --repository "$repository" --commit "$revision" \
  --cache "$work/cache" --output "$work/candidate"
"$py" -B -m scripts.atomvm_sync --check \
  --input "$work/candidate" --cache "$work/cache"
```

更新和联网准备可以分别指定 `--mirror`、`--registry-mirror` 和 `--skia-archive`，用于读取本机已有的 Git 对象与 Skia 原始归档。前两项必须提供包含所需提交的 Git 仓库，产品仓库的 origin 须与固定的 HTTPS 来源一致。只读镜像不要求切换分支。缺少显式指定的输入时停止，不换源。未指定时从固定仓库按提交取回对象，按端口修订取回原始归档。

| 候选目录中的文件 | 复核内容 |
| --- | --- |
| [source.json 格式](../../schemas/atomvm/source.json) | 仓库与完整提交。与锁中的来源及原始文件 SHA-256 一致 |
| [patches.lock.json 格式](../../schemas/atomvm/patches.lock.json) | registry、双摘要、Dawn、文件库存、各端口补丁、产品及试验选择、配置约束和两份 Linux 审计锁比对结果 |
| `changes.json` | 基线与候选锁摘要、逐文件和逐字段差异。首次比较没有旧锁。只供本次复核，保留在仓库外 |

工具分别按端口核对清单，Skia 还与固定 registry 的原件及 `file_differences` 交叉比对。仅解析受支持的静态来源和补丁声明，不执行 Skia 消费方的脚本。GN 选择按[调查基线](../../docs/skia-patch-management.md#11-核查基线)的两份选择脚本摘要与已复核的路径清单核对。若产品来源记录显式提供 `gn_patches`，则使用按端口顺序列出的相对路径子集。未识别的选择逻辑须先复核，不能从补丁编号猜测。

候选目录须为新目录。复核时从同一提交再次独立生成，比较两份文件和旧锁差异。若基线在评审中变化，重新生成候选。旧审计锁与新配方不一致时可检查差异，不能据此批准复现。按[版本更新规则](../../docs/skia-patch-management.md#24-版本更新与回退)确认输入后，由维护者在同一次提交纳入两份文件。工具不替使用者提交或推送。

## 按锁准备与离线复核

在已包含两份文件的受审提交上执行。首次按锁准备可以联网，后两条命令禁止联网。

```sh
"$py" -B -m scripts.atomvm_sync --locked --cache "$work/cache"
"$py" -B -m scripts.atomvm_sync --locked --offline --cache "$work/cache"
"$py" -B -m scripts.atomvm_sync --check --cache "$work/cache"
```

成功时标准输出为 JSON。构建方从 `--locked` 的结果取得 `builder_commit`、`commit`、`lock_sha256` 和 `snapshot`，将身份随本次构建冻结。只有核对过的 `candidate=false` 输入才用于复现。重试时从可信构建记录调用 `scripts.atomvm_sync.retry_snapshot(record, cache)`，读取原构建器提交中的锁并校验当前缓存里的对应快照。保留该提交的 Git 对象。旧快照缺失时先按原提交准备，不能拿当前新版本代替。

快照在 `<缓存根>/atomvm/<锁摘要>/` 下，包含 `recipe/`、`registry/ports/skia/` 和 `skia.tar.gz`。移动快照时保留只读属性。vcpkg 由端口应用补丁。独立 GN 试验用 `scripts.atomvm_patches.gn_lock` 投影有序输入，调用 `scripts.workspace.prepare_source` 在新工作目录应用一次。只有上游工具试验使用 `tools=True`。

校验失败时查看标准错误中的提交、锁及差异。确认无活动使用者和回退引用后，隔离损坏对象，再从相同来源按锁准备。同步器只清理自身本次创建的临时目录，不扫描淘汰已发布快照。完成这一步仍需独立核验 vcpkg 二进制缓存和目标运行环境。

## 复核 PAT-01

按[构建夹具说明](../../tests/build/README.md)生成 `SKIAFACTORY_BUILD_TEST_TOOLS`，使用调查基线 Skia 的 `bin/fetch-gn` 指定的 GN 修订。提供 `PAT01_MIRROR`、`PAT01_REGISTRY` 与 `PAT01_ARCHIVE`，分别指向含方案基线提交的 Skia 消费方仓库、含对应提交的 vcpkg registry 仓库和原始 Skia 归档。将以上四个变量导出后，在仓库根目录执行测试和进度查询。

```sh
"$py" -B -m unittest discover -s tests/cache/patches -v
python3 -B tools/progress.py --task PAT-01
```

基线测试读取原始对象并在私有目录实际应用两套试验补丁。构建测试使用合成端口和最小 GN 工程。缺少真实输入或工具表时会显示跳过，不能据此签收相应验收点。测试不生成生产锁或修改台账。

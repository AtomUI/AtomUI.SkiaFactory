# 验证 GN 和 Ninja 静态库构建

使用 Python 3.12 在仓库根目录运行。执行真实构建前，将
`SF_GN`、`SF_GN_IDENTITY`、`SF_NINJA`、`SF_CLANG` 设置为已准备的工具及 GN 身份文件路径。

```sh
pins=$(mktemp)
trap 'unlink "$pins"' EXIT
python3.12 -B - "$SF_GN" "$SF_GN_IDENTITY" "$SF_NINJA" "$SF_CLANG" > "$pins" <<'PY'
import json
from pathlib import Path
import sys

from scripts.build import native_tool_table

gn, identity, ninja, clang = map(Path, sys.argv[1:])
print(json.dumps(native_tool_table(gn, json.loads(identity.read_text()), ninja, clang)))
PY
SKIAFACTORY_BUILD_TEST_TOOLS="$pins" python3.12 -B -m unittest discover -s tests/build -v
```

真实编译用例构建两个带不同优化选项的静态库，核对 GN 默认值、SDK 选择、
归档响应文件展开和输出目录隔离。构建目录位于系统临时目录。省略工具表时只执行
命令解析、SDK 选择与构建身份测试，真实构建用例显示跳过。

# img_diff

批量识别 `a` 和 `b` 两个目录下相同的图片（递归子目录），文件名、所在位置不同也能找出来。

按 SHA-256 比较文件内容，找出字节完全一致的图片。

## 安装

需要 Python 3.14+。

```bash
uv sync
```

## 用法

第一个目录参数必填，第二个可选：只给一个目录时查找该目录**内部**的重复图片；给两个目录时比较两者**之间**相同的图片。支持相对路径和绝对路径。

两个目录必须是相互独立、没有包含关系的目录，否则会直接报错。

```bash
uv run img-diff a                               # 找出 a 目录内部的重复图片
uv run img-diff a b                             # 找出 a 和 b 之间相同的图片
uv run img-diff D:\photos\a D:\photos\b         # 绝对路径
uv run img-diff a --no-recursive                # 只看第一层，不进子目录
uv run img-diff a b --json                      # JSON 输出，方便脚本处理
uv run img-diff a --min-size 1                  # 忽略 0 字节文件
```

默认按字节比较，0 字节文件彼此视为相同；需要排除时用 `--min-size` 指定最小字节数。

输出示例：

```
a/photo.jpg
    = b/c/copy.jpg
    = b/photo.jpg

Matched 1 of 1 image in a and 2 of 3 images in b (2 pairs).
```

单目录模式示例（每个重复组先列出第一张，其余以 `=` 缩进列出）：

```
a/x.png
    = a/sub/y.png

Matched 2 of 3 images in a (1 pair).
```

对应的 JSON 使用 `duplicates` 数组，每组包含 `paths`：

```json
{
  "mode": "single",
  "duplicates": [
    {
      "paths": ["a/x.png", "a/sub/y.png"]
    }
  ],
  "summary": {"images": 3, "matched": 2, "groups": 1}
}
```

双目录模式的 JSON 同样按内容分组，`a` / `b` 是两边的路径数组；同一个 a 的多个 b 副本会合并到同一组：

```json
{
  "mode": "pair",
  "duplicates": [
    {
      "a": ["a/photo.jpg"],
      "b": [
        "b/copy/photo.jpg",
        "b/photo.jpg"
      ]
    }
  ],
  "summary": {
    "a_images": 1,
    "b_images": 3,
    "matched_a": 1,
    "matched_b": 2,
    "groups": 1,
    "pairs": 2
  }
}
```

## 辅助脚本

项目统一把生成的文件放在 `output/` 下，脚本中的路径都以项目根目录（`pyproject.toml` 所在目录）为基准解析，因此可以在任意工作目录运行。

- `a.ps1`：扫描单个目录，把 JSON 报告写入 `output/a.json`
- `ab.ps1`：比较两个目录，把 JSON 报告写入 `output/a_b.json`
- `a1.ps1`：在控制台打印单目录的文本报告
- `a1b1.ps1`：在控制台打印双目录的文本报告
- `src/wallpaper/diff_a_b.py`：读取 `output/a_b.json`，把 a、b 两侧的图片路径分别写入 `output/a.txt`、`output/b.txt`

`a1.ps1`、`a1b1.ps1` 等根目录下的 `.ps1` 脚本是本地辅助脚本，已被 `.gitignore` 忽略；它们里面的目录路径请按自己的环境修改。

```bash
uv run python src/wallpaper/diff_a_b.py
```

## 测试

```bash
uv run python -m unittest discover -s tests -v
```
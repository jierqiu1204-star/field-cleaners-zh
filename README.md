# 中文表格字段清洗

把表格中的日期、金额、枚举、布尔值和文本转成可供导入程序使用的值。每次返回 `Result(value, warnings, error, precision)`。调用方保留原始行号，隔离有 `error` 的行，并把 `warnings` 交给复核人员。空白金额与零金额可以区分。代码不联网、不写数据库，样例均为合成数据。

## 快速运行

Python 3.11 及以上版本。运行时只需标准库和 Asia/Shanghai 时区数据。已有时区数据时，解包后在本目录执行 `python smoke.py` 即可检查五类字段。完整测试可在独立环境中执行。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python smoke.py
```

Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1` 激活环境。如系统没有时区数据库，执行 `python -m pip install tzdata`。在离线环境可从预下载的 wheel 目录安装测试依赖。

## 使用示例

```python
from datetime import date
from cleaners import (
    clean_amount_fen, clean_bool, clean_date, clean_enum, clean_enum_batch,
    clean_text, load_synonyms,
)

table = load_synonyms()
assert clean_date(61).value == date(1900, 3, 1)
assert clean_date("2024年2月").precision == "month"
assert clean_amount_fen("1,234.56万").value == 1234560000
assert clean_enum("正常", "status", table).value == "active"
assert clean_bool("√").value is True
assert clean_text("\ufeff甲\n乙丙", limit=2).value == "甲乙"

rows, unknown = clean_enum_batch(["正常", "待核", "待核 ", ""], "status", table)
assert rows[1].warnings == ("ENUM_UNKNOWN",)
assert unknown == [{"field": "status", "value": "待核", "count": 2}]
```

## 输入约定

| 函数 | 支持格式与边界 |
|---|---|
| `clean_date(raw, *, today=None)` | 支持 `2024-2-9`、`2024/2/9`、`2024.2.9`、`2024年2月9日`、`20240209`、Excel 1900 序号、date 和 datetime。日期时间带偏移时先换算至上海，不带偏移时按上海当地时间取日。返回 date，精度为 day。仅有年月时取当月 1 日，精度为 month。 |
| `clean_amount_fen(raw)` | 整数和 Decimal 按元解释，文本支持 ¥、￥、元、万、万元、千分位、全角字符及括号负数。用 Decimal 乘 100 或 1000000，按 ROUND_HALF_UP 舍入一次，返回整数分。建议从源表读取原始金额文本，二进制浮点输入会被拒绝。空串、纯空白和 None 返回空值，0 返回整数 0。 |
| `clean_enum(raw, field, table)` | 按字段映射同义词。归一全半角、首尾空白及大小写。可将同一批中一个字段的所有输入传给 `clean_enum_batch`，得到逐行结果与未知值计数。空白不计数。 |
| `clean_bool(raw)` | 是、Y、√、有、1、true 对应真。否、N、×、无、0、false 对应假。英文不区分大小写。 |
| `clean_text(raw, *, limit=None, single_line=True)` | 去除 BOM、零宽空格、连接符、非连接符、单词连接符和不间断空格。单行模式去换行。传入 `single_line=False` 则保留换行。清除后按 Unicode 码点截断，负长度上限会抛出 ValueError。 |

### 日期歧义

- 两位年份按 2000 至 2099 年处理，同时保留告警。可传入固定的 `today=date(2024, 2, 29)` 复现范围检查，五年后没有 2 月 29 日时用 2 月 28 日。
- Excel 1900 系统将 1900 年误作闰年。序号 60 无有效公历日期，返回 DATE_INVALID。序号 61 起扣掉虚构的一天。忽略表示日内时间的小数部分。未启用 1904 系统。
- 八位数字优先按紧凑日期解析。文本 `2024.01`、`24.01` 优先按年月解析。若源列是 Excel 序号，传入数值或 Decimal 可消除点号歧义。

| 序号 | 1 | 32 | 59 | 61 | 62 | 367 | 25569 | 36526 |
|---|---|---|---|---|---|---|---|---|
| 公历日期 | 1900-01-01 | 1900-02-01 | 1900-02-28 | 1900-03-01 | 1900-03-02 | 1901-01-01 | 1970-01-01 | 2000-01-01 |

### 添加同义词

每批调用一次 `load_synonyms()`，也可传入其他配置文件路径。默认读取同目录的 `synonyms.yaml`。使用 YAML 1.2 的 JSON 兼容子集，保留引号、方括号和大括号，不使用注释或缩进式 YAML。配置按字段、标准值和别名数组分层。标准值本身也会被识别。同一字段里归一化后相同的别名指向两个标准值时，加载会抛出 ValueError。调用前须确认字段存在，未配置的字段名会触发 KeyError。

示例中 `status` 标准值为 active、suspended、churned，`tier` 独立配置。批次汇总按字段和清理过首尾空白、全半角的未知文本分组，保留未知文本的大小写。各批次之间不共享计数。

## 问题代码

| 代码 | 级别 | 含义 |
|---|---|---|
| DATE_INVALID | 错误 | 格式不支持、日期不存在、序号非正或序号 60 |
| DATE_AMBIGUOUS | 警告 | 两位年份，请复核世纪 |
| DATE_OUT_OF_RANGE | 警告 | 早于 2000 年或晚于基准日期五年后 |
| AMOUNT_RANGE | 错误 | 输入了金额区间 |
| AMOUNT_INVALID | 错误 | 金额类型、单位、正负号或千分位格式不正确 |
| ENUM_UNKNOWN | 警告 | 当前字段的同义词表未收录该值 |
| BOOL_UNKNOWN | 警告 | 布尔输入无法识别 |
| TEXT_TRUNCATED | 警告 | 清理后的文本超过长度上限 |

## 验证

`test_cleaners.py` 含 87 组参数化测试，日期 36、金额 21、枚举 8、布尔 14、文本 8，另有批次汇总与截断回归 2 项。`test_edges.py` 补充 31 项，覆盖跨日、闰日、舍入、异常配置、批次隔离等情况。共 120 项。命令及实测输出见 [test-results.txt](test-results.txt)。

```sh
python -m pytest --collect-only -q test_cleaners.py
python -m pytest -q test_cleaners.py::test_dates test_cleaners.py::test_bad_dates
python -m pytest -q test_cleaners.py::test_amount test_cleaners.py::test_range
python -m pytest -q test_cleaners.py::test_batch
grep -n 'float' cleaners.py
```

最后一条检查实现中是否出现二进制浮点类型名称。无匹配时 grep 返回 1。使用 `shasum -a 256 -c SHA256SUMS` 或 `sha256sum -c SHA256SUMS` 核对原始文件的 SHA-256 摘要，检出时保留 LF 换行。

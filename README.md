# 扫雷变体逻辑推理

把棋盘上已知的数字、旗标和规则转成 Z3 约束，检查某一格是否有确定结论。在多种解都成立或求解超时时避免把猜测当成证明。

## 快速开始

Python 3.11，安装依赖后运行小棋盘穷举对照和提示测试。

```sh
python -m pip install -r requirements.txt
python -m unittest -v
```

```python
from reader import Cell, VisibleBoard
from engine import get_hint

board = VisibleBoard("demo", "V", 1, 2, ["V"], 1,
                     [[Cell("clue", "O", 1), Cell("hidden")]], {})
print(get_hint(board, 4))
```

棋盘规则 V 表示标准棋盘，单格线索类型 O 表示普通相邻计数。示例中右侧格子必为雷。

[测试](test_helper.py) 对照 3×3 棋盘穷举结果，检查连通、成对、平衡等全局规则，也覆盖错误旗标、歧义和超时。测试覆盖范围不等于所有混合规则。此版本只接收可见棋盘，不读取游戏进程、资源或存档。

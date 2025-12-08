# 停车场内外H5文件分割工具

## 项目简介

本工具用于处理自动代客泊车（AVP）场景的H5数据文件，根据闸机位置和停车位分布将数据分割为停车场内外两部分。这对于训练和评估不同场景下的自动驾驶算法非常有用。

## 核心功能

1. **Event分组**：自动从clip_key中提取event信息并分组
2. **区域识别**：基于闸机位置和停车位分布智能识别停车场内外区域
3. **数据分割**：将每个event的数据按区域分割成独立的H5文件
4. **Clip重组**：自动将帧数据重新组织成标准200帧的clips
5. **短Clip处理**：支持创建不足200帧的短clips并添加特殊标签

## 工作原理

### 1. 数据结构
```
输入H5文件
└── clips (多个events混合)
    ├── clip_1 (event_A)
    ├── clip_2 (event_A)
    ├── clip_3 (event_B)
    └── ...

输出目录
├── event_A_inside.h5
├── event_A_outside.h5
├── event_B_inside.h5
└── event_B_outside.h5
```

### 2. 处理流程
```
1. 读取H5文件 → 2. 提取event信息 → 3. 按event分组
                                        ↓
6. 生成H5文件 ← 5. 重组clips ← 4. 分割内外区域
```

### 3. 区域判断逻辑

```python
# 根据停车位数量判断
if 闸机前停车位 > 闸机后停车位:
    前段 = 停车场内
    后段 = 停车场外
elif 闸机前停车位 < 闸机后停车位:
    前段 = 停车场外
    后段 = 停车场内
else:
    # 停车位相等时默认都是停车场内
    前段 = 停车场内
    后段 = 停车场内
```

## 安装要求

### 系统要求
- Python 3.6+
- Linux/Unix系统（脚本使用Linux路径格式）

### 依赖包
```bash
pip install tqdm
pip install h5py  # 如果h5_manager需要
```

### 自定义模块
需要确保以下模块可用：
- `common.h5_manager.H5Reader`
- `common.h5_manager.H5Writer`

## 使用方法

### 基本用法

```bash
python split_parking_h5.py \
    --input_h5 /path/to/input.h5 \
    --output_dir /path/to/output
```

### 完整参数示例

```bash
python split_parking_h5.py \
    --input_h5 /data/input.h5 \
    --output_dir /data/output \
    --data_dir /data/raw/backhaul \
    --max_events 10 \
    --frame_interval_ms 40 \
    --debug
```

### 测试模式

在脚本中已经提供了测试函数：

```python
def test_parking_split():
    """测试停车场分割功能"""
    import sys
    sys.argv = ['split_parking_h5.py',
                '--input_h5', '/path/to/test.h5',
                '--output_dir', '/tmp/test_output',
                '--max_events', '1',
                '--debug']
    main()

# 运行测试
if __name__ == "__main__":
    test_parking_split()  # 取消注释main()并使用这个
```

## 命令行参数详解

### 必需参数

| 参数 | 类型 | 说明 | 示例 |
|-----|------|------|------|
| `--input_h5` | string | 输入H5文件路径 | `/data/input.h5` |
| `--output_dir` | string | 输出目录路径 | `/data/output` |

### 可选参数

| 参数 | 类型 | 默认值 | 说明 |
|-----|------|--------|------|
| `--data_dir` | string | 预设路径 | 原始数据目录（包含raw_info） |
| `--max_events` | int | None | 限制处理的event数量（测试用） |
| `--frame_interval_ms` | int | 40 | 帧间隔（毫秒）<br>40ms=25fps<br>33ms≈30fps<br>50ms=20fps |
| `--debug` | flag | False | 启用调试模式，显示详细日志 |

## 输出说明

### 文件命名
- `event_{event_id}_inside.h5`：停车场内数据
- `event_{event_id}_outside.h5`：停车场外数据

### Clip命名格式
- 标准clip：`{event_id}_{region}_{timestamp}`
- 短clip：`{event_id}_{region}_{timestamp}_short`

### 标签说明
- `parking_inside`：停车场内数据
- `parking_outside`：停车场外数据
- `short_clip`：不足200帧的短clip

### 统计信息示例
```
2025-12-08 10:30:45 - INFO - ==================================================
2025-12-08 10:30:45 - INFO - 处理完成:
2025-12-08 10:30:45 - INFO - 处理的events: 5
2025-12-08 10:30:45 - INFO - 停车场内总帧数: 15000
2025-12-08 10:30:45 - INFO - 停车场外总帧数: 12000
2025-12-08 10:30:45 - INFO - ==================================================
```

## 数据要求

### 输入H5文件
- 必须包含有效的clips数据
- Clip key格式：`car_avp_e2e_backhaul_日期_event_id_时间戳`
- 每个clip包含frames列表

### 原始数据目录结构
```
data_dir/
└── 日期 (如 2025-07-11)/
    └── event_id (如 4929252213)/
        └── raw_info/
            ├── traj_optimized.json  # 轨迹数据
            └── hpp_map.json         # 地图数据（包含闸机和停车位）
```

### 必需数据字段

#### traj_optimized.json
```json
{
    "timestamp": {
        "trans": {
            "x": 1.23,
            "y": 4.56,
            "z": 0.0
        }
    }
}
```

#### hpp_map.json
```json
{
    "gate_pole": [
        {
            "geometry": [[x1, y1, z1], [x2, y2, z2], ...]
        }
    ],
    "parking_spaces": [
        {
            "geometry": [[x1, y1, z1], [x2, y2, z2], ...]
        }
    ]
}
```

## 处理限制

### 当前版本限制
1. **单闸机限制**：只处理包含恰好1个闸机的event
2. **完整数据要求**：必须有完整的轨迹和地图数据
3. **顺序处理**：event按顺序处理，不支持并行

### 跳过的情况
- 闸机数量 ≠ 1
- 缺少轨迹或地图文件
- JSON文件解析失败
- 无法找到对应的event目录

## 故障排除

### 常见问题

**Q1: 提示"无法找到event的数据目录"**
```
A: 检查以下几点：
1. data_dir路径是否正确
2. 日期文件夹是否存在
3. event_id是否正确
4. raw_info文件夹是否完整
```

**Q2: 处理速度慢**
```
A: 优化建议：
1. 使用--max_events参数先测试少量数据
2. 确保数据存储在高速存储设备上
3. 检查日志找出瓶颈（使用--debug）
```

**Q3: 内存不足**
```
A: 解决方案：
1. 分批处理event
2. 使用max_events参数
3. 增加系统swap空间
```

**Q4: 输出文件为空**
```
A: 可能原因：
1. 时间戳匹配失败
2. 所有帧被判断为unknown区域
3. 使用--debug查看详细信息
```

## 性能优化建议

### 当前性能
- 每个event处理时间：约10-30秒（取决于clip数量）
- 内存使用：约1-2GB（取决于event大小）

### 优化方向
1. **并行处理**：使用multiprocessing处理不同event
2. **缓存优化**：缓存频繁访问的地图数据
3. **批量写入**：批量写入H5文件而非逐个clip写入
4. **内存管理**：处理完一个event立即释放内存

## 开发和调试

### 启用调试模式
```bash
python split_parking_h5.py \
    --input_h5 input.h5 \
    --output_dir output \
    --debug  # 显示详细日志
```

### 调试日志示例
```
2025-12-08 10:30:45 - DEBUG - 分析event区域: /data/2025-07-11/4929252213
2025-12-08 10:30:45 - DEBUG - 轨迹项数量: 1500
2025-12-08 10:30:45 - DEBUG - Clip处理结果: 200个有效帧
```

### 添加自定义逻辑
```python
# 在determine_frame_region函数中添加自定义判断逻辑
def determine_frame_region(timestamp, gate_idx, before_region, after_region, traj_items):
    # ... 现有逻辑 ...
    
    # 添加自定义判断
    if custom_condition:
        return 'custom_region'
    
    return region
```

## 版本历史

### v2.0 (2025-12-08)
- ✅ 引入logging模块替代print
- ✅ 添加frame_interval_ms参数
- ✅ 改进错误处理
- ✅ 清理调试代码
- ✅ 优化输出格式

### v1.0 (初始版本)
- ✅ 基本的event分组功能
- ✅ 停车场内外区域识别
- ✅ Clip重组功能
- ✅ 短clip支持

## 许可证

请参考项目的LICENSE文件。

## 联系方式

如有问题或建议，请联系开发团队。

---

**注意**：本工具专为特定的AVP数据格式设计，使用前请确保数据格式匹配。

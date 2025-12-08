# 停车场H5分割脚本改进说明

## 主要改进项

### 1. 日志系统升级
**改进前：**
- 使用大量 `print()` 语句
- 调试信息和正常输出混在一起
- 无法控制日志级别

**改进后：**
- 引入 `logging` 模块
- 可通过 `--debug` 参数控制日志级别
- 日志包含时间戳和级别信息
- 统一的日志格式

```python
# 新增日志配置函数
def setup_logging(debug=False):
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
```

### 2. 可配置的帧间隔参数
**改进前：**
- 硬编码 `frame_interval_ms = 40`
- 假设所有数据都是25fps

**改进后：**
- 新增 `--frame_interval_ms` 命令行参数
- 默认值为40ms，但可根据实际数据调整
- 提高了脚本的灵活性

### 3. 清理代码
**改进前：**
- 包含大量调试用的 `print()` 语句
- 有被注释掉的代码段
- 调试信息过于详细

**改进后：**
- 删除了所有调试性质的打印语句
- 清理了注释掉的代码（第388-396行）
- 调试信息改用 `logging.debug()`，可通过参数控制

### 4. 改进的错误处理
**改进前：**
```python
except:
    pass
```

**改进后：**
```python
except Exception as e:
    logging.error(f"具体错误信息: {str(e)}", exc_info=True)
```
- 更具体的异常处理
- 保留异常堆栈信息（在debug模式下）
- 更好的错误追踪能力

### 5. 优化的标签管理
**改进前：**
- 短clip标签包含冗余的 `"short_clip"` 重复

**改进后：**
- 简化标签逻辑
- `short_clip_tags` 参数只传递区域标签（`parking_inside` 或 `parking_outside`）
- 自动添加 `"short_clip"` 标签

### 6. 改进的输出格式
**改进前：**
- 输出信息混乱
- 统计信息不够突出

**改进后：**
- 使用分隔线突出重要信息
- 统一的输出格式
- 更清晰的进度提示

### 7. 测试函数更新
**改进前：**
```python
sys.argv = [..., '--max_events', '1']
```

**改进后：**
```python
sys.argv = [..., '--max_events', '1', '--debug']
```
- 测试时自动启用调试模式
- 便于问题诊断

## 使用示例

### 基本使用
```bash
python split_parking_h5.py \
    --input_h5 /path/to/input.h5 \
    --output_dir /path/to/output \
    --data_dir /path/to/data_raw
```

### 测试模式（只处理1个event）
```bash
python split_parking_h5.py \
    --input_h5 /path/to/input.h5 \
    --output_dir /path/to/output \
    --data_dir /path/to/data_raw \
    --max_events 1 \
    --debug
```

### 自定义帧率（如30fps）
```bash
python split_parking_h5.py \
    --input_h5 /path/to/input.h5 \
    --output_dir /path/to/output \
    --data_dir /path/to/data_raw \
    --frame_interval_ms 33
```

## 参数说明

| 参数 | 必需 | 默认值 | 说明 |
|-----|------|--------|------|
| `--input_h5` | 是 | - | 输入H5文件路径 |
| `--output_dir` | 是 | - | 输出目录 |
| `--data_dir` | 否 | 预设路径 | 原始数据目录 |
| `--max_events` | 否 | None | 最大处理event数量（测试用） |
| `--frame_interval_ms` | 否 | 40 | 帧间隔（毫秒） |
| `--debug` | 否 | False | 启用调试模式 |

## 日志级别说明

### INFO级别（默认）
- 显示主要处理流程
- 统计信息
- 警告信息
- 错误信息

### DEBUG级别（--debug）
- 所有INFO级别的信息
- 详细的处理过程
- 变量值和中间结果
- 异常堆栈信息

## 注意事项

1. **依赖项**：确保 `common.h5_manager` 模块可用
2. **路径兼容性**：脚本在Linux环境下运行，注意路径格式
3. **内存使用**：处理大文件时注意内存占用
4. **数据完整性**：确保输入H5文件和原始数据目录结构完整

## 已知限制

1. 只处理包含1个闸机的event
2. 假设帧率恒定（可通过参数调整）
3. 需要完整的 `raw_info` 数据（`traj_optimized.json` 和 `hpp_map.json`）

## 后续优化建议

1. **并行处理**：使用多进程处理不同的event，提高处理速度
2. **断点续传**：支持从中断点继续处理
3. **自动帧率检测**：从数据中自动识别帧率
4. **进度保存**：将处理进度保存到文件，便于追踪
5. **配置文件支持**：支持从配置文件读取参数

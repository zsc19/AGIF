#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
停车场内外H5文件分割脚本（基于event重写版本）

功能：读取H5文件，按event分组clips，根据闸机位置和停车位分布将每个event分割为停车场内外两段。

核心逻辑：
1. 按event_id分组clips（event_id从clip_key中提取）
2. 每个event只处理有1个闸机的情况
3. 根据闸机位置找到分割点
4. 根据停车位数量判断哪段是停车场内外
5. 将两段数据重新组装成H5文件（每200帧为1个clip）

使用方法：
python split_parking_h5.py --input_h5 input.h5 --output_dir ./output [--max_events 1]

参数说明：
- --input_h5: 输入H5文件路径
- --output_dir: 输出目录
- --data_dir: 原始数据目录（默认已设置）
- --max_events: 最大处理event数量，用于测试（可选）
- --frame_interval_ms: 帧间隔（毫秒），默认40ms（25fps）
- --debug: 启用调试模式
"""

import argparse
import os
import json
import sys
import logging
from tqdm import tqdm
from collections import defaultdict

# 添加common路径
code_workspace = os.path.dirname(os.path.abspath(__file__)).split('/parking/')[0]
sys.path.append(f'{code_workspace}/common')
from common.h5_manager import H5Reader, H5Writer


# 配置日志
def setup_logging(debug=False):
    """配置日志系统"""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )


def extract_event_info_from_clip_key(clip_key):
    """
    从clip_key中提取event信息

    Args:
        clip_key: clip的key，格式类似：car_avp_e2e_backhaul_2025-07-11_4929252213_1752168879953269077
                                      其中4929252213是event_id，1752168879953269077是时间戳

    Returns:
        tuple: (date, event_id, timestamp) 或 (None, None, None) 如果解析失败
    """
    try:
        # clip_key格式：car_avp_e2e_backhaul_日期_event_id_时间戳
        parts = clip_key.split('_')
        if len(parts) >= 7:
            date = parts[4]  # 2025-07-11
            event_id = parts[5]  # 4929252213
            timestamp = parts[6]  # 1752168879953269077
            return date, event_id, int(timestamp)
    except Exception as e:
        logging.debug(f"解析clip_key失败: {clip_key}, 错误: {e}")
    return None, None, None


def find_event_dir_by_event_id(data_dir, event_id, date):
    """
    根据event_id和日期找到对应的event文件夹

    Args:
        data_dir: 基础数据目录（backhaul层级）
        event_id: event ID
        date: 日期字符串，如 '2025-07-11'

    Returns:
        str: event文件夹路径，如果找不到返回None
    """
    try:
        # 构造event文件夹路径
        event_path = os.path.join(data_dir, date, event_id)
        if os.path.exists(event_path):
            # 检查是否包含raw_info文件夹和必要文件
            traj_json_path = os.path.join(event_path, "raw_info", "traj_optimized.json")
            map_json_path = os.path.join(event_path, "raw_info", "hpp_map.json")
            if os.path.exists(traj_json_path) and os.path.exists(map_json_path):
                return event_path
        logging.debug(f"未找到event文件夹: {event_path}")
        return None
    except Exception as e:
        logging.error(f"查找event文件夹时出错: {str(e)}")
        return None


def analyze_event_parking_regions(event_dir, traj_items):
    """
    分析整个event的停车场内外区域划分

    Args:
        event_dir: event数据目录，包含raw_info文件夹
        traj_items: 排序后的轨迹数据项列表 [(timestamp_str, data), ...]

    Returns:
        tuple: (gate_idx, before_region, after_region)
               gate_idx: 闸机位置索引
               before_region: 闸机前区域类型 ('inside' 或 'outside')
               after_region: 闸机后区域类型 ('inside' 或 'outside')
    """
    try:
        logging.debug(f"分析event区域: {event_dir}")
        logging.debug(f"轨迹项数量: {len(traj_items) if traj_items else 0}")

        # 检查traj_items是否有效
        if not traj_items:
            logging.warning(f"轨迹数据为空: {event_dir}")
            return None, None, None

        # 读取地图数据
        map_json_path = os.path.join(event_dir, "raw_info", "hpp_map.json")
        if not os.path.exists(map_json_path):
            logging.warning(f"地图文件不存在: {map_json_path}")
            return None, None, None

        with open(map_json_path, 'r') as f:
            amap = json.load(f)

        # 检查闸机数量（必须是1个）
        gate_list = amap.get('gate_pole', [])
        if len(gate_list) != 1:
            logging.info(f"Event {os.path.basename(event_dir)} 闸机数量为{len(gate_list)}，跳过（只处理1个闸机的情况）")
            return None, None, None

        # 计算闸机中心
        def _avg_pt(pts):
            n = len(pts)
            sx = sum(p[0] for p in pts)
            sy = sum(p[1] for p in pts)
            sz = sum(p[2] for p in pts)
            return [sx / n, sy / n, sz / n]

        gate_geometry = gate_list[0]['geometry']
        gate_center = _avg_pt(gate_geometry)

        # 找到闸机最近的轨迹索引
        def _d2_gate(val):
            p = val['trans']
            return (p['x'] - gate_center[0])**2 + (p['y'] - gate_center[1])**2

        gate_idx = min(range(len(traj_items)), key=lambda i: _d2_gate(traj_items[i][1]))

        # 统计闸机前后停车位数量
        ps_list = amap.get('parking_spaces', [])
        if not ps_list:
            logging.warning(f"{event_dir} 没有停车位数据，假设全部在停车场内")
            return gate_idx, 'inside', 'inside'

        def _ps_center(ps):
            return _avg_pt(ps['geometry'])

        # 预提取轨迹点坐标
        before_pts = [(v['trans']['x'], v['trans']['y']) for _, v in traj_items[:gate_idx]]
        after_pts = [(v['trans']['x'], v['trans']['y']) for _, v in traj_items[gate_idx:]]

        # 空间距离阈值
        near_thresh = 8.0
        near_thresh2 = near_thresh * near_thresh

        def _min_d2_to_segment(center_xy, seg_pts):
            if not seg_pts:
                return float('inf')
            cx, cy = center_xy
            md2 = float('inf')
            for x, y in seg_pts:
                d2 = (x - cx)*(x - cx) + (y - cy)*(y - cy)
                if d2 < md2:
                    md2 = d2
            return md2

        before_hit = 0
        after_hit = 0
        for ps in ps_list:
            c = _ps_center(ps)
            if _min_d2_to_segment((c[0], c[1]), before_pts) <= near_thresh2:
                before_hit += 1
            if _min_d2_to_segment((c[0], c[1]), after_pts) <= near_thresh2:
                after_hit += 1

        # 根据停车位数量判断区域
        # 停车位多的区域是停车场内，少的区域是停车场外
        if before_hit > after_hit:
            return gate_idx, 'inside', 'outside'   # 闸机前多 → 闸机前是内，闸机后是外
        elif after_hit > before_hit:
            return gate_idx, 'outside', 'inside'   # 闸机后多 → 闸机前是外，闸机后是内
        else:
            # 停车位数量相等，假设都在停车场内
            logging.warning(f"{event_dir} 闸机前后停车位数量相等，假设都在停车场内")
            return gate_idx, 'inside', 'inside'

    except Exception as e:
        logging.error(f"分析event区域时出错: {str(e)}", exc_info=True)
        return None, None, None


def determine_frame_region(timestamp, gate_idx, before_region, after_region, traj_items):
    """
    根据时间戳判断单帧所属区域

    Args:
        timestamp: 帧时间戳
        gate_idx: 闸机位置索引
        before_region: 闸机前区域类型
        after_region: 闸机后区域类型
        traj_items: 排序后的轨迹数据项列表

    Returns:
        str: 'inside' 或 'outside'
    """
    try:
        # 找到时间戳对应的索引
        target_ts_str = str(timestamp)
        frame_idx = None
        for i, (ts_str, _) in enumerate(traj_items):
            if ts_str == target_ts_str:
                frame_idx = i
                break

        if frame_idx is None:
            # 如果找不到精确匹配，使用最近的时间戳
            min_diff = float('inf')
            for i, (ts_str, _) in enumerate(traj_items):
                diff = abs(int(ts_str) - timestamp)
                if diff < min_diff:
                    min_diff = diff
                    frame_idx = i

        if frame_idx is None:
            return 'unknown'

        # 根据闸机位置判断区域
        if frame_idx < gate_idx:
            return before_region
        else:
            return after_region

    except Exception as e:
        logging.debug(f"判断帧区域时出错: {str(e)}")
        return 'unknown'


def create_clips_from_frames(frames, base_name, min_clip_size=200, allow_short_clips=False, short_clip_tags=None):
    """
    将帧数据重新组织成clips

    Args:
        frames: 帧数据列表
        base_name: 基础名称，用于生成clip_key
        min_clip_size: 最小的clip大小，默认200
        allow_short_clips: 是否允许创建不足min_clip_size的短clip，默认False
        short_clip_tags: 短clip的标签列表，默认None

    Returns:
        list: clips列表，每个clip包含帧数据
    """
    clips = []
    clip_size = min_clip_size

    for i in range(0, len(frames), clip_size):
        clip_frames = frames[i:i + clip_size]
        if len(clip_frames) >= clip_size:  # 保留完整的clip (200帧或更多)
            # 生成clip_key
            first_timestamp = clip_frames[0].get('timestamp', 0)
            clip_key = f"{base_name}_{first_timestamp}"

            clip_data = {
                'key': clip_key,
                'frames': clip_frames,
                'tags': []  # 完整clip默认无特殊标签
            }
            clips.append(clip_data)

    # 处理剩余的帧（如果还有剩余帧但不足200帧）
    remaining_frames = len(frames) % clip_size
    if remaining_frames > 0:
        if allow_short_clips:
            # 创建短clip
            remaining_start_idx = len(frames) - remaining_frames
            remaining_clip_frames = frames[remaining_start_idx:]

            # 生成clip_key
            first_timestamp = remaining_clip_frames[0].get('timestamp', 0)
            clip_key = f"{base_name}_{first_timestamp}_short"

            # 准备标签
            tags_to_write = (short_clip_tags or []) + ["short_clip"]

            clip_data = {
                'key': clip_key,
                'frames': remaining_clip_frames,
                'tags': tags_to_write
            }
            clips.append(clip_data)
            logging.info(f"创建短clip: {clip_key}, {remaining_frames} 帧, 标签: {tags_to_write}")
        else:
            logging.warning(f"{base_name} 有 {remaining_frames} 帧数据不足以形成完整clip，将被丢弃")

    return clips


def write_clips_to_h5(clips, output_path):
    """
    将clips写入H5文件

    Args:
        clips: clips列表，每个clip包含'key', 'frames', 'tags'字段
        output_path: 输出H5文件路径
    """
    if not clips:
        return

    try:
        writer = H5Writer(output_path, mode='w')

        for clip in clips:
            # 将帧数据转换为适合H5的格式
            clip_data = {
                'frames': clip['frames'],
                'tags': clip.get('tags', [])
            }
            clip_key = clip['key']
            writer.write_clip(clip_data, clip_key)

        writer.close()
        logging.info(f"已写入 {len(clips)} 个clips到 {output_path}")

    except Exception as e:
        logging.error(f"写入H5文件 {output_path} 时出错: {str(e)}", exc_info=True)
        try:
            writer.close()
        except:
            pass


def split_parking_h5(input_h5, output_dir, data_dir, max_events=None, frame_interval_ms=40):
    """
    将H5文件按event分组并按停车场内外分割

    Args:
        input_h5: 输入H5文件路径
        output_dir: 输出目录
        data_dir: 原始数据目录（包含raw_info文件夹）
        max_events: 最大处理event数量，用于测试（None表示处理全部）
        frame_interval_ms: 帧间隔（毫秒），用于计算帧时间戳
    """
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)

    logging.info(f"输入H5: {input_h5}")
    logging.info(f"输出目录: {output_dir}")
    logging.info(f"数据目录: {data_dir}")
    logging.info(f"帧间隔: {frame_interval_ms}ms")
    logging.info(f"最大处理events: {max_events if max_events else '全部'}")

    # 初始化H5读取器
    reader = H5Reader.get_instance(input_h5, using_shm=False)
    total_clips = reader.total_clips

    logging.info(f"总共有 {total_clips} 个clips需要处理")

    # 第一遍：按event分组clips
    event_groups = defaultdict(list)  # event_id -> [(clip_id, clip_key, timestamp), ...]

    logging.info("正在分组clips...")
    for clip_id in tqdm(range(total_clips), desc="分组clips"):
        try:
            clip_data, clip_key = reader.read_clip_with_key(clip_id)
            if clip_data is None:
                continue

            # 从clip_key提取event信息
            date, event_id, timestamp = extract_event_info_from_clip_key(clip_key)
            if event_id and timestamp:
                event_groups[event_id].append((clip_id, clip_key, timestamp, date))
        except Exception as e:
            logging.error(f"处理clip_id {clip_id}时出错: {str(e)}")
            continue

    logging.info(f"共找到 {len(event_groups)} 个events")

    # 按时间戳排序每个event内的clips
    for event_id in event_groups:
        event_groups[event_id].sort(key=lambda x: x[2])  # 按时间戳排序

    # 限制处理数量（用于测试）
    if max_events:
        event_ids = list(event_groups.keys())[:max_events]
        event_groups = {eid: event_groups[eid] for eid in event_ids}

    # 统计信息
    total_inside_frames = 0
    total_outside_frames = 0
    processed_events = 0

    # 处理每个event
    for event_id, clips_info in tqdm(event_groups.items(), desc="处理events"):
        try:
            if not clips_info:
                continue

            # 获取event的基本信息
            first_clip_date = clips_info[0][3]  # 第一个clip的日期

            # 找到对应的event目录
            event_dir = find_event_dir_by_event_id(data_dir, event_id, first_clip_date)
            if event_dir is None:
                logging.warning(f"无法找到event {event_id} 的数据目录，跳过")
                continue

            # 读取轨迹数据
            traj_json_path = os.path.join(event_dir, "raw_info", "traj_optimized.json")
            if not os.path.exists(traj_json_path):
                logging.warning(f"轨迹文件不存在: {traj_json_path}，跳过event {event_id}")
                continue

            try:
                with open(traj_json_path, 'r') as f:
                    traj = json.load(f)

                # 检查traj是否有效
                if not traj or not isinstance(traj, dict):
                    logging.warning(f"轨迹数据无效: {traj_json_path}")
                    continue

                # 轨迹按时间排序
                traj_items = sorted(traj.items(), key=lambda x: x[0])

            except json.JSONDecodeError as e:
                logging.error(f"JSON解析失败: {traj_json_path}, 错误: {e}")
                continue
            except Exception as e:
                logging.error(f"轨迹加载异常: {traj_json_path}, 错误: {e}")
                continue

            # 分析event的区域划分
            gate_idx, before_region, after_region = analyze_event_parking_regions(event_dir, traj_items)
            if gate_idx is None:
                logging.warning(f"无法分析event {event_id} 的区域划分，跳过")
                continue

            logging.info(f"Event {event_id}: 闸机位置={gate_idx}, 前区域={before_region}, 后区域={after_region}")

            # 收集所有帧数据
            inside_frames = []
            outside_frames = []

            # 处理event中的每个clip
            for clip_id, clip_key, timestamp, _ in clips_info:
                try:
                    clip, _ = reader.read_clip_with_key(clip_id)
                    if clip is None:
                        continue

                    # 从clip_key中提取起始时间戳
                    clip_key_parts = clip_key.split('_')
                    if len(clip_key_parts) >= 7:
                        try:
                            base_timestamp = int(clip_key_parts[6])  # 最后一个部分是时间戳
                        except (ValueError, IndexError):
                            logging.warning(f"无法从clip_key提取时间戳: {clip_key}")
                            continue
                    else:
                        logging.warning(f"clip_key格式不正确: {clip_key}")
                        continue

                    # 读取clip的帧数据
                    frame_count = 0
                    for i, frame_data in enumerate(clip['frames']):
                        # 计算帧的时间戳：基础时间戳 + 帧索引 * 帧间隔
                        frame_timestamp = base_timestamp + (i * frame_interval_ms * 1000000)  # 转换为纳秒

                        # 为frame添加timestamp字段（用于后续clip_key生成）
                        frame_data['timestamp'] = frame_timestamp

                        # 判断帧所属区域
                        region = determine_frame_region(frame_timestamp, gate_idx, before_region, after_region, traj_items)
                        if region == 'inside':
                            inside_frames.append(frame_data)
                            frame_count += 1
                        elif region == 'outside':
                            outside_frames.append(frame_data)
                            frame_count += 1

                    logging.debug(f"Clip处理结果: {frame_count}个有效帧")

                except Exception as e:
                    logging.error(f"处理clip {clip_key} 时出错: {str(e)}")
                    continue

            # 将帧数据重新组织成clips并写入H5文件
            processed_events += 1

            logging.info(f"Event {event_id} 统计: inside_frames={len(inside_frames)}, outside_frames={len(outside_frames)}")

            # 处理停车场内数据（允许短clip）
            if inside_frames:
                inside_clips = create_clips_from_frames(
                    inside_frames,
                    f"{event_id}_inside",
                    allow_short_clips=True,
                    short_clip_tags=["parking_inside"]
                )
                inside_output = os.path.join(output_dir, f"event_{event_id}_inside.h5")
                write_clips_to_h5(inside_clips, inside_output)
                total_inside_frames += len(inside_frames)
                logging.info(f"写入inside: {len(inside_clips)} 个clips, {len(inside_frames)} 帧")
            else:
                logging.info(f"Event {event_id} 没有inside数据")

            # 处理停车场外数据（允许短clip）
            if outside_frames:
                outside_clips = create_clips_from_frames(
                    outside_frames,
                    f"{event_id}_outside",
                    allow_short_clips=True,
                    short_clip_tags=["parking_outside"]
                )
                outside_output = os.path.join(output_dir, f"event_{event_id}_outside.h5")
                write_clips_to_h5(outside_clips, outside_output)
                total_outside_frames += len(outside_frames)
                logging.info(f"写入outside: {len(outside_clips)} 个clips, {len(outside_frames)} 帧")
            else:
                logging.info(f"Event {event_id} 没有outside数据")

        except Exception as e:
            logging.error(f"处理event {event_id} 时出错: {str(e)}", exc_info=True)
            continue

    # 输出统计信息
    logging.info("\n" + "="*50)
    logging.info("处理完成:")
    logging.info(f"处理的events: {processed_events}")
    logging.info(f"停车场内总帧数: {total_inside_frames}")
    logging.info(f"停车场外总帧数: {total_outside_frames}")
    logging.info("="*50)

    # 关闭读取器
    reader.close()


def main():
    parser = argparse.ArgumentParser(description='停车场内外H5文件分割脚本（基于event重写版本）')
    parser.add_argument('--input_h5', required=True, type=str, help='输入H5文件路径')
    parser.add_argument('--output_dir', required=True, type=str, help='输出目录')
    parser.add_argument('--data_dir', required=False, type=str,
                        default="/high_perf_store3/ad_algo_localization/users/zhousichi/parking-data_surface_parking_lot_250905v1/data_raw/car/avp/e2e/backhaul",
                        help='原始数据目录（包含raw_info文件夹）')
    parser.add_argument('--max_events', type=int, default=None,
                        help='最大处理event数量，用于测试（默认处理全部）')
    parser.add_argument('--frame_interval_ms', type=int, default=40,
                        help='帧间隔（毫秒），默认40ms对应25fps')
    parser.add_argument('--debug', action='store_true',
                        help='启用调试模式')

    args = parser.parse_args()

    # 设置日志
    setup_logging(args.debug)

    # 检查输入文件是否存在
    if not os.path.exists(args.input_h5):
        logging.error(f"输入H5文件不存在: {args.input_h5}")
        sys.exit(1)

    if not os.path.exists(args.data_dir):
        logging.error(f"数据目录不存在: {args.data_dir}")
        sys.exit(1)

    # 执行分割
    split_parking_h5(
        args.input_h5,
        args.output_dir,
        args.data_dir,
        args.max_events,
        args.frame_interval_ms
    )


def test_parking_split():
    """测试停车场分割功能"""
    import sys
    # 模拟命令行参数
    sys.argv = ['split_parking_h5.py',
                '--input_h5', '/high_perf_store3/ad_algo_localization/integrate_training_data_8.0/data_clip/zsc_data_check_pipeline/2025_ground_data_check/ground_data_check_1124.h5',
                '--output_dir', '/tmp/test_output',
                '--data_dir', '/high_perf_store3/ad_algo_localization/users/zhousichi/parking-data_surface_parking_lot_250905v1/data_raw/car/avp/e2e/backhaul',
                '--max_events', '1',
                '--debug']

    main()


if __name__ == "__main__":
    main()

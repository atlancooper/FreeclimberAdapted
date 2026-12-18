# -*- coding: utf-8 -*-
"""Bilingual (Chinese / English) localization and preference storage for FreeClimber."""

import json
import os
import sys


def _settings_path():
    if sys.platform == 'win32':
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    elif sys.platform == 'darwin':
        base = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support')
    else:
        base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    cfg_dir = os.path.join(base, 'FreeClimber')
    os.makedirs(cfg_dir, exist_ok=True)
    return os.path.join(cfg_dir, 'settings.json')


def load_saved_language(default='en'):
    try:
        p = _settings_path()
        if os.path.isfile(p):
            with open(p, 'r', encoding='utf-8') as f:
                data = json.load(f)
            lang = data.get('lang', default)
            if lang in ('zh', 'en'):
                return lang
    except Exception:
        pass
    return default


def save_language(lang):
    try:
        p = _settings_path()
        data = {}
        if os.path.isfile(p):
            with open(p, 'r', encoding='utf-8') as f:
                data = json.load(f)
        data['lang'] = lang
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


STRINGS = {
    'zh': {
        'app_title': 'FreeClimber {version} · 果蝇攀爬行为智能分析',
        'subtitle_no_video': '尚未导入视频 · 点击「打开视频」或直接拖入视频文件',
        'subtitle_video': '{name}  ·  {w}×{h}  ·  共 {n} 帧 ({fps} fps)',

        # Top header buttons
        'btn_open_video': '打开视频',
        'btn_load_cfg': '导入配置',
        'btn_save_cfg': '保存配置',
        'btn_batch': '批量处理',
        'btn_lang': 'EN',
        'tip_lang': 'Switch interface to English / 切换为英文界面',

        # Sidebar section titles
        'sec_calibration': '1 · 比例尺与帧率',
        'sec_roi': '2 · 检测区域 (ROI)',
        'sec_spot': '3 · 粒子检测参数',
        'sec_analysis': '4 · 分析与过滤',
        'sec_project': '5 · 命名与输出目录',

        # Calibration labels & tips
        'lbl_px_cm': '像素 / 厘米',
        'tip_px_cm': '每 1 厘米对应的像素数。可手动测量，也可点击下方「✨ 自动识别果蝇管」按试管尺寸自动换算。',
        'lbl_vial_size': '果蝇管宽度 (cm)',
        'tip_vial_size': '单支果蝇管的实际外径宽度（默认 2.5 cm）。自动识别仅按管宽换算像素/厘米，兼容单管与双管拼接实验。',
        'lbl_fps': '帧率 (fps)',
        'tip_fps': '视频每秒帧数，导入视频时会自动尝试读取。',
        'chk_cm_sec': '速度换算为 cm/s',
        'tip_cm_sec': '勾选后最终速度单位为 厘米/秒；不勾选为 像素/帧。',

        # ROI labels & tips
        'roi_hint': '拖拽框选区域，拖红框四角/边可微调，拖框内可平移',
        'btn_auto_vials': '✨ 自动识别果蝇管与标定',
        'tip_auto_vials': '自动统计含果蝇的管数、逐管精准框选（绿框），并按果蝇管宽度 (默认 2.5 cm) 自动换算像素/厘米。',
        'btn_auto_run': '⚡ 一键全自动出速度',
        'btn_auto_run_per_vial': '⚡ 一键全自动测速 · 全程模式',
        'btn_auto_run_half_to_top': '⚡ 一键全自动测速 · 半数达顶(T50)',
        'btn_auto_run_fixed_sec': '⚡ 一键全自动测速 · 固定 {sec:g}s',
        'tip_auto_run': '按上方选定的计时方案一键执行：自动识别果蝇管（含梯形透视校正）+ 按管宽标定 + 自动追踪出速度！',
        'status_auto_detecting': '正在自动识别果蝇管并按管宽 {w} cm 换算比例尺...',
        'status_auto_detected': '自动识别到 {n} 支果蝇管（管宽 {w_px:.1f} px → {px_cm:.1f} 像素/cm），已跳转到实验起点第 {f} 帧',
        'msg_auto_fail_title': '自动识别未找到有效管子',
        'msg_auto_fail_body': '无法从当前视频片段自动识别果蝇管：\n\n{err}\n\n建议先用下方时间轴剪切出果蝇明显爬升的片段，或在画面中手动拖动红框。',
        'lbl_x': 'X 起点',
        'lbl_y': 'Y 起点',
        'lbl_w': '宽度 W',
        'lbl_h': '高度 H',
        'chk_fixed_roi': '锁定框选尺寸（拖动平移）',
        'tip_fixed_roi': '勾选后锁定当前宽高不变，按住拖动即可平滑移动红框位置（单击不会误跳转）。',

        # Spot parameters
        'lbl_diameter': '果蝇直径 (奇数)',
        'tip_diameter': '估计单只果蝇在画面中的像素直径，必须为奇数（常用 5、7、9）。',
        'lbl_maxsize': '最大直径',
        'tip_maxsize': '允许识别的最大目标直径，超过此值的大噪点会被过滤（常用 9~15）。',
        'lbl_minmass': '最小亮度质量',
        'tip_minmass': '目标的最低总灰度强度（MinMass），调大可过滤弱噪点，调小可避免漏检。',
        'lbl_threshold': '信号阈值',
        'tip_threshold': '填 "auto" 自动计算最佳信号阈值，也可填具体数字手动控制灵敏度。',
        'lbl_ecc': '圆度范围 (低 - 高)',
        'tip_ecc': '偏心率范围 0~1（0=正圆，1=细长条）。果蝇通常在 0 ~ 0.6 之间。',

        # Analysis parameters
        'lbl_vials': '果蝇管数量',
        'tip_vials': 'ROI 区域内并排放置的管子数量，程序会按 X 坐标自动等分。',
        'lbl_timing_mode': '速度计算方案',
        'lbl_timing_short': '方案',
        'timing_per_vial': '全程检测（各管独立窗 · 默认）',
        'timing_half_to_top': '半数达顶即止（T50 · 同时间）',
        'timing_fixed_sec': '固定前 N 秒（同时间窗）',
        'lbl_fixed_sec': '秒:',
        'tip_fixed_sec': '仅「固定前 N 秒」模式使用：统一取剪辑起点后的前 N 秒（例如 5 或 10 秒）计算各管速度并截取图表与跟踪视频。',
        'tip_timing_mode': '① 全程检测（默认）：原版 FreeClimber 方式，各管独立找最线性滑窗。\n② 首个管子半数达顶即止（T50）：任意管中位数高度达 80% 管高即统一停止，所有管在同一时间窗内对比，六宫格曲线与导出视频同步截取至停止点。\n③ 固定前 N 秒：统一截取前 N 秒做同时间窗对比（类似经典 RING 实验）。',
        'lbl_window': '滑窗帧数',
        'tip_window': '仅「全程检测」模式使用：局部线性回归的连续帧窗口长度（通常 1.5~2 秒）。',
        'lbl_bg_frames': '背景帧区间',
        'tip_bg_frames': '用于计算中值静止背景的起止帧。默认与下方时间轴剪辑区间同步。',
        'lbl_check_frame': '检查帧号',
        'tip_check_frame': '运行检测后用于预览识别效果的单帧编号，也可在右侧时间轴点击「设为检查帧」。',
        'chk_trim_outliers': '自动裁切边缘异常点 (上下 / 左右)',
        'tip_trim_outliers': '剔除画面最边缘的反光或管壁噪点，数值越大越保守（TB=上下，LR=左右）。',

        # Project parameters
        'lbl_naming': '文件命名模板 (下划线分隔)',
        'tip_naming': '按视频文件名下划线分段定义列名，例如 geno_sex_day_rep 对应 w1118_m_2_1.mp4。',
        'lbl_vial_vars': '分组标识段数',
        'tip_vial_vars': '文件名中前几段属于固定分组信息（如基因型+性别=2），将作为结果的 Vial_ID 前缀。',
        'lbl_project': '项目目录',
        'tip_project': '配置文件 (.cfg) 和批量处理最终汇总表 (results.csv) 的保存目录。',
        'btn_dir': '选择',

        # Sidebar bottom actions
        'chk_save_on_test': '测试时同时导出全部图表和 CSV（稍慢）',
        'tip_save_on_test': '调参阶段建议不勾选（约 2~3 秒出图）；确定满意后可在结果页自由勾选导出高清图片。',
        'btn_run_test': '▶  运行参数检测',
        'btn_back_roi': '↺  返回画面框选 / 剪辑',
        'btn_view_results': '📊  返回检测结果',
        'tip_view_results': '保留上次检测结果，无需重新计算即可随时切回查看。',

        # Splash screen
        'splash_sub': '果蝇攀爬行为智能分析  ·  adapted by Zhenyu',
        'splash_init': '正在加载 FreeClimber...',
        'splash_mpl': '正在加载高清绘图引擎...',
        'splash_det': '正在加载粒子追踪与视频解码引擎...',
        'splash_ui': '正在准备主界面...',

        # Results speed strip & export toolbar
        'res_speeds_title': '每组果蝇攀爬速度（共 {n} 管）',
        'res_mean_badge': '各管平均: {m:.3f} ± {sd:.3f} {u}',
        'res_mean_single_badge': '平均速度: {m:.3f} {u}',
        'tip_mean_badge': '全部单管攀爬速度的算术平均值 ± 标准差 (Mean ± SD)，推荐用于统计比较。',
        'res_overall_badge': '合池拟合: {v:.3f} {u} (R={r:.3f})',
        'res_timing_t50_badge': '⏱ T50 半数达顶止 @ {sec:.2f}s (管{v})',
        'res_timing_t50_notop_badge': '⏱ 同时间窗 ({sec:.2f}s · 未达半数)',
        'res_timing_fixed_badge': '⏱ 固定前 {sec:.1f}s (同时间窗)',
        'res_timing_pervial_badge': '⏱ 全程各管独立窗',
        'tip_overall_badge': '原版 FreeClimber 的 "all" 指标：将所有管果蝇合并后用同一时间窗拟合斜率。',
        'res_vial_lbl': '管 {v}',
        'res_all_lbl': '合池拟合',
        'res_r_range': 'R={r:.3f} · {f0}–{f1}',
        'btn_copy_speeds': '复制速度',
        'status_speeds_copied': '已复制每组爬行速度表到剪贴板，可直接粘贴到 Excel！',
        'btn_export_hd_imgs': '导出高清图片...',
        'btn_export_track_vids': '导出跟踪视频...',
        'tip_export_hd_imgs': '自由勾选要导出的高清诊断图片（支持 300 / 600 DPI）与 CSV 数据表。',
        'tip_export_track_vids': '选择生成「原背景+点点跟踪视频」或「纯坐标点攀爬视频（无原背景）」。',
        'tl_hint_results': '结果模式下仍可点击播放或拖动黑线指针，实时查看每一帧的粒子识别情况！',

        # Export Tracking Videos dialog
        'vid_dlg_title': '导出粒子跟踪视频',
        'vid_dlg_desc': '请选择要生成的新视频类型（将导出当前检测区间内的全部跟踪帧）：',
        'vid_chk_overlay': '1. 原视频 + 粒子点点跟踪视频（保留原画面，每帧叠加分管彩圈与轨迹）',
        'vid_chk_dots': '2. 纯坐标点攀爬视频（去除原背景，仅保留干净坐标系与彩色果蝇点点向上攀爬）',
        'vid_lbl_trail': '轨迹尾迹帧数：',
        'vid_lbl_outdir': '保存文件夹：',
        'vid_btn_export': '开始生成视频',
        'vid_err_none': '请至少勾选一种要生成的视频类型。',
        'vid_prog_overlay': '正在生成「原视频+点点跟踪」视频 ({cur}/{tot} 帧)...',
        'vid_prog_dots': '正在生成「纯坐标点攀爬」视频 ({cur}/{tot} 帧)...',
        'vid_done_title': '跟踪视频生成完成',
        'vid_done_body': '已成功生成以下视频文件：\n\n{files}',

        # Export HD Images dialog
        'img_dlg_title': '自由选择导出高清结果图片与数据表',
        'img_dlg_desc': '勾选需要导出的高清照片（支持期刊印刷级 300 / 600 DPI）：',
        'img_k_summary_6panel': '6 宫格完整诊断总览图（含纯坐标点图 + 每管速度柱状图 + 顶部速度汇总）',
        'img_k_velocity_curve': '各管攀爬曲线 + 每组爬行速度柱状图（高清独立图）',
        'img_k_check_frame': '当前时间轴检查帧识别叠加高清图（帧 #{f}）',
        'img_k_diagnostic': '标准 4 宫格诊断图（回归起止帧 / 攀爬曲线 / 全程轨迹）',
        'img_k_roi': 'ROI 框选区域与分管边界高清图',
        'img_k_processed': '裁剪原帧 / 中值背景 / 减背景三联对比图',
        'img_k_mass_signal': '粒子质量 (Mass) 与信号强度 (Signal) 分布直方图（可选）',
        'img_k_spot_check': '完整粒子指标检查图（圆度 / 质量 / 信号）',
        'img_chk_coords_xlsx': '导出全部时间点坐标表 Excel (.coordinates.xlsx — 含逐帧每只果蝇 x/y 坐标、各管逐帧均高、速度汇总)',
        'img_chk_csvs': '同时导出原版 CSV 数据表 (.raw.csv / .filtered.csv / .slopes.csv)',
        'img_lbl_dpi': '图片清晰度 (DPI)：',
        'img_dpi_300': '300 DPI（标准高清，推荐）',
        'img_dpi_600': '600 DPI（超清论文发表级）',
        'img_lbl_outdir': '保存文件夹：',
        'img_btn_all': '全选',
        'img_btn_none': '全不选',
        'img_btn_export': '导出选中图片',
        'img_err_none': '请至少勾选一项要导出的图片或 CSV。',
        'img_prog': '正在导出高清图片 ({cur}/{tot})：{key} ...',
        'img_done_title': '高清图片导出完成',
        'img_done_body': '已成功导出 {n} 个文件至：\n{out_dir}',

        # Timeline / visual video trimmer
        'tl_title': '可视化视频时间轴与拖动剪切',
        'tl_play': '播放',
        'tl_pause': '暂停',
        'tl_clip_range': '剪辑区间: {s} – {e} 帧（共 {n} 帧 · {dur:.2f}s）',
        'tl_analyzed_range': '分析区间 ({tag}): {s} – {e} 帧（共 {n} 帧 · {dur:.2f}s）',
        'tl_tag_t50': 'T50达顶止',
        'tl_tag_fixed': '固定时长',
        'tl_cur_frame': '当前: 第 {f} 帧 ({t:.2f}s)',
        'tl_set_check': '设为检查帧',
        'tl_sync_bg': '同步背景区间',
        'tl_reset': '重置剪切',
        'tl_export': '导出剪辑 MP4',
        'tl_hint': '拖动蓝色左右滑块直接剪切视频起止帧 · 点击或拖动指针实时预览任意帧',
        'tip_tl_set_check': '将当前预览帧设为检测结果展示的检查帧（Check Frame）。',
        'tip_tl_sync_bg': '勾选后，拖动剪辑滑块时自动同步更新「背景帧区间」。',
        'tip_tl_export': '将当前蓝色剪辑区间内的片段单独导出为新的 .mp4 视频文件。',

        # Welcome & canvas titles
        'welcome_title': '欢迎使用 FreeClimber',
        'welcome_body': (
            '只需 4 步即可完成果蝇攀爬速度定量分析：\n'
            '① 点击上方「打开视频」或直接把视频文件拖入窗口\n'
            '② 拖动下方蓝色时间轴剪切片段，在画面上拖动红框选 ROI\n'
            '③ 点击左侧「运行参数检测」查看结果、每组速度并逐帧回看\n'
            '④ 自由导出高清图片/跟踪视频，或保存配置后一键批量处理'
        ),
        'roi_canvas_title': '第 {f} / {total} 帧  ·  拖动红框选择 ROI  ·  下方时间轴可拖动剪切',

        # Status & dialogs
        'status_ready': '就绪 · 点击「打开视频」或拖入视频文件开始，也可直接点击「批量处理」',
        'status_loading': '正在加载视频: {name} ...',
        'status_loaded': '已加载 {name}（{n} 帧, {w}×{h}, 耗时 {dt:.2f}s）— 可拖动画面选 ROI，下方拖动剪切',
        'status_roi_back': '已返回画面预览（内存缓存秒开）— 可继续微调 ROI 或时间轴剪切',
        'status_roi_drag': '松开鼠标完成 ROI 区域框选...',
        'status_roi_set': 'ROI 已更新: X={x}, Y={y}, 宽={w}, 高={h} — 点击左侧「运行参数检测」验证效果',
        'status_testing': '正在运行参数检测...',
        'status_test_done': '检测完成（耗时 {dt:.2f}s）— 可点击「返回画面框选」继续微调，或点击「保存配置」',
        'status_test_fail': '参数检测失败，请检查参数设置。',
        'status_cfg_loaded': '已载入配置: {path}',
        'status_cfg_saved': '配置已保存: {path}',
        'status_check_set': '已将第 {f} 帧设为检查帧 (Check Frame)',
        'status_exporting': '正在导出剪切视频 ({cur}/{tot} 帧)...',
        'status_exported': '剪切视频已导出: {path}（共 {n} 帧）',

        # Progress steps from detector
        'prog_load': '正在加载参数...',
        'prog_step1': '步骤 1/4：正在裁剪 ROI 与计算中值背景...',
        'prog_step2': '步骤 2/4：正在多线程识别每帧果蝇位置...',
        'prog_step3_save': '步骤 3/4：正在过滤噪点、计算回归并保存图表...',
        'prog_step3': '步骤 3/4：正在过滤噪点与计算攀爬斜率...',
        'prog_step4': '步骤 4/4：正在绘制 6 宫格诊断图...',

        # Message boxes
        'msg_load_err_title': '视频加载失败',
        'msg_load_err_body': '无法加载视频：\n{path}\n\n错误详情：{err}',
        'msg_test_err_title': '参数检测异常',
        'msg_test_err_body': '检测过程中发生错误：\n\n{err}\n\n建议检查 ROI 范围、剪辑区间、果蝇直径、最小亮度质量或阈值设置。',
        'msg_saved_title': '配置已保存',
        'msg_saved_body': '配置文件已保存至：\n{path}\n\n接下来可以直接点击顶部「批量处理」一键处理整个项目文件夹。',
        'msg_export_done_title': '视频剪切导出成功',
        'msg_export_done_body': '已成功导出 {n} 帧至：\n{path}',
        'msg_export_err_title': '视频导出失败',

        # File dialogs
        'dlg_open_video': '选择要分析的视频文件',
        'dlg_open_cfg': '选择配置文件 (.cfg)',
        'dlg_open_prc': '选择自定义清单 (.prc)',
        'dlg_select_dir': '选择项目文件夹',
        'dlg_export_mp4': '保存剪切后的视频 (.mp4)',

        # Batch dialog
        'batch_title': '智能批量处理视频 (FreeClimber)',
        'batch_sec_files': '1 · 选择视频（可整个文件夹，也可任选数个视频）',
        'batch_btn_folder': '选择文件夹...',
        'batch_btn_files': '选择多个视频...',
        'batch_chk_sub': '包含子文件夹',
        'batch_btn_all': '全选',
        'batch_btn_none': '取消',
        'batch_btn_clear': '清空',
        'batch_count': '已选 {sel} / {tot} 个视频',
        'batch_out_hint': '输出说明：将在所选视频目录内自动新建 FreeClimber_Batch_时间/ 文件夹，实时保存 Excel 速度总表与每个视频的识别核对截图。',
        'batch_out_dir_set': '输出目录将新建在：{folder}\\FreeClimber_Batch_...',
        'batch_sec_mode': '2 · 识别、计时模式与数据导出选项',
        'batch_mode_auto': '✨ 全自动识别果蝇管与管宽标定（推荐，无需 .cfg）',
        'batch_mode_cfg': '使用固定配置文件 (.cfg)：',
        'batch_vial_w_lbl': '果蝇管宽度 (cm)：',
        'batch_timing_lbl': '速度计算方式：',
        'batch_fixed_sec_lbl': '秒数：',
        'batch_chk_coords': '同时导出每个视频的全部时间点坐标表（在 coordinates/ 子目录保存 .coordinates.xlsx 与 .filtered.csv）',
        'batch_cfg_lbl': '配置文件 (.cfg)：',
        'batch_browse': '浏览...',
        'batch_sec_prog': '3 · 处理进度（随时可中止，做到哪是哪，已完成结果即时保存）',
        'batch_status_idle': '请先点击上方「选择文件夹...」或「选择多个视频...」添加待处理视频。',
        'batch_open_out': '打开输出文件夹',
        'batch_start': '▶ 开始批量处理',
        'batch_stop': '⏹ 中止处理',
        'batch_close': '关闭',
        'batch_no_videos': '请至少勾选 1 个要处理的视频文件。',
        'batch_no_found': '所选文件夹中未找到支持的视频文件（.mp4 / .mov / .avi / .h264 / .mkv）。',
        'batch_missing_cfg': '请先选择一个有效的 .cfg 配置文件。',
        'batch_stopping': '⏹ 正在中止处理（已完成的视频数据与截图已保存，请稍候...）',
        'batch_dlg_pick_folder': '选择包含果蝇视频的文件夹',
        'batch_dlg_pick_files': '选择一个或多个果蝇视频（按住 Ctrl / Shift 可多选）',
        'batch_done_title': '批量处理完成',
        'batch_done_body': '处理完成！成功 {ok} 个，失败 {fail} 个。\n\nExcel 汇总表与各视频识别截图已保存至：\n{out_dir}',
        'batch_stopped_title': '批量处理已中止',
        'batch_stopped_body': '已按你的要求中止处理（做到哪是哪）：\n已完成 {ok} 个，失败 {fail} 个。\n\n已完成部分的 Excel 速度表与识别截图已完整保存至：\n{out_dir}',
    },

    'en': {
        'app_title': 'FreeClimber {version} · Climbing Velocity Analyzer',
        'subtitle_no_video': 'No video loaded · Click "Open Video" or drag & drop a file here',
        'subtitle_video': '{name}  ·  {w}×{h}  ·  {n} frames ({fps} fps)',

        # Top header buttons
        'btn_open_video': 'Open Video',
        'btn_load_cfg': 'Load Config',
        'btn_save_cfg': 'Save Config',
        'btn_batch': 'Batch Process',
        'btn_lang': '中文',
        'tip_lang': '切换为中文界面 / Switch interface to Chinese',

        # Sidebar section titles
        'sec_calibration': '1 · Calibration & FPS',
        'sec_roi': '2 · Region of Interest (ROI)',
        'sec_spot': '3 · Spot Detection',
        'sec_analysis': '4 · Analysis & Filtering',
        'sec_project': '5 · Naming & Output',

        # Calibration labels & tips
        'lbl_px_cm': 'Pixels / cm',
        'tip_px_cm': 'Pixels per centimeter. Measure manually or click "Auto-Detect Vials" to calibrate automatically.',
        'lbl_vial_size': 'Vial width (cm)',
        'tip_vial_size': 'Outer width/diameter of a single vial (default 2.5 cm). Calibration uses width only, supporting both single and stacked double vials.',
        'lbl_fps': 'Frame rate (fps)',
        'tip_fps': 'Video frame rate (frames per second), auto-detected when loading video.',
        'chk_cm_sec': 'Convert velocity to cm/s',
        'tip_cm_sec': 'Output slopes in cm/sec when checked, or pixels/frame when unchecked.',

        # ROI labels & tips
        'roi_hint': 'Drag to draw ROI; drag corners/edges to resize, or inside to move',
        'btn_auto_vials': '✨ Auto-Detect Vials',
        'tip_auto_vials': 'Automatically count active vials, draw per-vial green boxes, and calibrate px/cm from vial width (default 2.5 cm).',
        'btn_auto_run': '⚡ Auto-Detect & Run',
        'btn_auto_run_per_vial': '⚡ Auto-Detect & Run · Full Clip',
        'btn_auto_run_half_to_top': '⚡ Auto-Detect & Run · T50 Stop',
        'btn_auto_run_fixed_sec': '⚡ Auto-Detect & Run · Fixed {sec:g}s',
        'tip_auto_run': 'One-click using the selected timing mode above: auto-detect vials (with perspective trapezoid fit), calibrate px/cm, and compute speeds!',
        'status_auto_detecting': 'Auto-detecting vials & calibrating (width {w} cm)...',
        'status_auto_detected': 'Detected {n} vials ({w_px:.1f} px → {px_cm:.1f} px/cm), jumped to experiment start (Frame #{f})',
        'msg_auto_fail_title': 'Auto-Detection Failed',
        'msg_auto_fail_body': 'Could not auto-detect vials from the current clip:\n\n{err}\n\nTip: Trim the timeline to the active climbing segment or draw the ROI manually.',
        'lbl_x': 'X pos',
        'lbl_y': 'Y pos',
        'lbl_w': 'Width',
        'lbl_h': 'Height',
        'chk_fixed_roi': 'Lock ROI size (drag to move)',
        'tip_fixed_roi': 'Keep current width and height fixed; drag smoothly to reposition the ROI without accidental jumps.',

        # Spot parameters
        'lbl_diameter': 'Diameter (odd)',
        'tip_diameter': 'Estimated spot diameter in pixels. Must be an odd integer (typically 5, 7, or 9).',
        'lbl_maxsize': 'Max Diameter',
        'tip_maxsize': 'Maximum spot diameter to accept; larger artifacts are rejected (typically 9–15).',
        'lbl_minmass': 'Min Mass',
        'tip_minmass': 'Minimum integrated brightness of a detected spot. Increase to suppress dim noise.',
        'lbl_threshold': 'Signal Threshold',
        'tip_threshold': 'Use "auto" for automatic peak-valley thresholding, or enter a numeric threshold.',
        'lbl_ecc': 'Eccentricity (Low – High)',
        'tip_ecc': 'Circularity range 0–1 (0 = circular, 1 = elongated). Flies are typically 0 to 0.6.',

        # Analysis parameters
        'lbl_vials': 'Number of vials',
        'tip_vials': 'Number of vertical vials inside the ROI; evenly binned along the x-axis.',
        'lbl_timing_mode': 'Timing Mode',
        'lbl_timing_short': 'Mode',
        'timing_per_vial': 'Full clip (per-vial · default)',
        'timing_half_to_top': 'Half to top (T50 · same time)',
        'timing_fixed_sec': 'Fixed first N sec (same time)',
        'lbl_fixed_sec': 'Sec:',
        'tip_fixed_sec': 'Used in "Fixed duration" mode only: evaluate all vials over the first N seconds (e.g. 5 or 10 s) and truncate charts & exported videos to that window.',
        'tip_timing_mode': '1. Full clip (default): original FreeClimber independent per-vial sliding window.\n2. T50 half-to-top: stops as soon as >=50% of flies in the fastest vial reach 80% height; compares all vials over the exact same window and truncates 6-panel plots & exported videos at the stop frame.\n3. Fixed N sec: compares all vials over the first N seconds (classic RING-style window).',
        'lbl_window': 'Window size (frames)',
        'tip_window': 'Used in "Full clip" mode only: sliding window length for local linear regression (~1.5–2 seconds).',
        'lbl_bg_frames': 'Background frames',
        'tip_bg_frames': 'Start–end frame range used to compute the median background image.',
        'lbl_check_frame': 'Check frame',
        'tip_check_frame': 'Frame displayed in the diagnostic spot overlay; also settable from the timeline bar.',
        'chk_trim_outliers': 'Trim edge outliers (TB / LR)',
        'tip_trim_outliers': 'Automatically trim outlier spots near ROI edges (TB = top/bottom, LR = left/right sensitivity).',

        # Project parameters
        'lbl_naming': 'Naming pattern (underscore-sep)',
        'tip_naming': 'Underscore-delimited metadata fields matching filenames (e.g. geno_sex_day_rep).',
        'lbl_vial_vars': 'Vial ID variables',
        'tip_vial_vars': 'Number of leading filename fields identifying each vial across replicates.',
        'lbl_project': 'Project folder',
        'tip_project': 'Parent folder for saving .cfg files and batch-processing videos into results.csv.',
        'btn_dir': 'Browse',

        # Sidebar bottom actions
        'chk_save_on_test': 'Save PNGs & CSVs on Test (slower)',
        'tip_save_on_test': 'Leave unchecked for fast ~2–3s tuning; export selected HD images anytime from the Results bar.',
        'btn_run_test': '▶  Test Parameters',
        'btn_back_roi': '↺  Back to ROI & Trimmer',
        'btn_view_results': '📊  Back to Results',
        'tip_view_results': 'Return immediately to your cached detection results without recomputing.',

        # Splash screen
        'splash_sub': 'Climbing Velocity Analyzer  ·  adapted by Zhenyu',
        'splash_init': 'Loading FreeClimber...',
        'splash_mpl': 'Loading plotting engine...',
        'splash_det': 'Loading particle tracker & video codec...',
        'splash_ui': 'Preparing workspace...',

        # Results speed strip & export toolbar
        'res_speeds_title': 'Climbing Velocity ({n} vials)',
        'res_mean_badge': 'Mean: {m:.3f} ± {sd:.3f} {u}',
        'res_mean_single_badge': 'Mean: {m:.3f} {u}',
        'tip_mean_badge': 'Arithmetic Mean ± SD across all individual vial velocities (recommended for group statistics).',
        'res_overall_badge': 'Pooled: {v:.3f} {u} (R={r:.3f})',
        'res_timing_t50_badge': '⏱ T50 half-to-top @ {sec:.2f}s (V{v})',
        'res_timing_t50_notop_badge': '⏱ Same window ({sec:.2f}s · <50%)',
        'res_timing_fixed_badge': '⏱ Fixed {sec:.1f}s (same window)',
        'res_timing_pervial_badge': '⏱ Full clip (per-vial)',
        'tip_overall_badge': 'Original FreeClimber "all" metric: pools spots from all vials into one shared regression.',
        'res_vial_lbl': 'Vial {v}',
        'res_all_lbl': 'Pooled',
        'res_r_range': 'R={r:.3f} · {f0}–{f1}',
        'btn_copy_speeds': 'Copy Speeds',
        'status_speeds_copied': 'Per-vial climbing speeds copied to clipboard (ready to paste into Excel).',
        'btn_export_hd_imgs': 'Export HD Images...',
        'btn_export_track_vids': 'Export Track Videos...',
        'tip_export_hd_imgs': 'Choose which high-DPI (300 / 600 DPI) result photos and CSV tables to export.',
        'tip_export_track_vids': 'Generate Tracking-Overlay video and/or Background-Free Coordinates-Only climbing video.',
        'tl_hint_results': 'Results mode: scrub or press Play to inspect tracked spots on every frame in real time!',

        # Export Tracking Videos dialog
        'vid_dlg_title': 'Export Particle Tracking Videos',
        'vid_dlg_desc': 'Select which new MP4 videos to generate across the tested clip range:',
        'vid_chk_overlay': '1. Original Video + Tracking Overlay (colored tracking circles & trails on every fly)',
        'vid_chk_dots': '2. Dots-Only Coordinates Video (no original background — clean coordinate grid + climbing dots)',
        'vid_lbl_trail': 'Trail length (frames):',
        'vid_lbl_outdir': 'Output folder:',
        'vid_btn_export': 'Generate Videos',
        'vid_err_none': 'Please select at least one video type to generate.',
        'vid_prog_overlay': 'Rendering Tracking-Overlay video ({cur}/{tot} frames)...',
        'vid_prog_dots': 'Rendering Dots-Only Coordinates video ({cur}/{tot} frames)...',
        'vid_done_title': 'Tracking Videos Generated',
        'vid_done_body': 'Successfully generated:\n\n{files}',

        # Export HD Images dialog
        'img_dlg_title': 'Export Selected HD Images & Data',
        'img_dlg_desc': 'Select which high-resolution PNG photos to export (300 / 600 DPI):',
        'img_k_summary_6panel': '6-Panel Diagnostic Summary (Dots-Only Coords + Velocity Bar Chart + Speed Header)',
        'img_k_velocity_curve': 'Climbing Curves + Per-Vial Velocity Bar Chart (HD)',
        'img_k_check_frame': 'Current Timeline Check Frame Overlay (Frame #{f})',
        'img_k_diagnostic': 'Standard 4-Panel Diagnostic Plot (start/end/curves/all spots)',
        'img_k_roi': 'ROI Selection & Vial Boundaries Plot',
        'img_k_processed': 'Cropped / Median Background / Subtracted Comparison',
        'img_k_mass_signal': 'Mass & Signal Distribution Histograms (optional)',
        'img_k_spot_check': 'Full Spot Metrics Check (Ecc / Mass / Signal)',
        'img_chk_coords_xlsx': 'Export Per-Frame Coordinates Excel (.coordinates.xlsx — every fly x,y + per-frame means + slopes)',
        'img_chk_csvs': 'Also export legacy CSV tables (.raw.csv / .filtered.csv / .slopes.csv)',
        'img_lbl_dpi': 'Image DPI:',
        'img_dpi_300': '300 DPI (Standard HD, recommended)',
        'img_dpi_600': '600 DPI (Publication Ultra-HD)',
        'img_lbl_outdir': 'Output folder:',
        'img_btn_all': 'Select All',
        'img_btn_none': 'Clear All',
        'img_btn_export': 'Export Selected',
        'img_err_none': 'Please check at least one image or CSV option to export.',
        'img_prog': 'Exporting HD images ({cur}/{tot}): {key} ...',
        'img_done_title': 'HD Images Exported',
        'img_done_body': 'Successfully exported {n} file(s) to:\n{out_dir}',

        # Timeline / visual video trimmer
        'tl_title': 'Visual Video Timeline & Drag-to-Trim',
        'tl_play': 'Play',
        'tl_pause': 'Pause',
        'tl_clip_range': 'Trim Range: {s} – {e} ({n} frames · {dur:.2f}s)',
        'tl_analyzed_range': 'Analyzed ({tag}): {s} – {e} ({n} frames · {dur:.2f}s)',
        'tl_tag_t50': 'T50 Stop',
        'tl_tag_fixed': 'Fixed',
        'tl_cur_frame': 'Frame {f} ({t:.2f}s)',
        'tl_set_check': 'Set Check Frame',
        'tl_sync_bg': 'Sync BG Range',
        'tl_reset': 'Reset Trim',
        'tl_export': 'Export Clip MP4',
        'tl_hint': 'Drag blue left/right handles to trim start & end frames · Click or drag playhead to scrub live',
        'tip_tl_set_check': 'Set the current preview frame as the diagnostic Check Frame.',
        'tip_tl_sync_bg': 'Automatically keep Background frames synced with the trimmed clip range.',
        'tip_tl_export': 'Export the selected blue trim range to a standalone .mp4 clip.',

        # Welcome & canvas titles
        'welcome_title': 'Welcome to FreeClimber',
        'welcome_body': (
            'Analyze Drosophila climbing velocity in 4 simple steps:\n'
            '1. Click "Open Video" above or drag & drop a video file here\n'
            '2. Drag the blue timeline handles to trim, and drag on preview to set ROI\n'
            '3. Click "Test Parameters" to inspect speeds, plots & scrub every frame\n'
            '4. Export HD images / tracking videos, or Save Config for Batch Process'
        ),
        'roi_canvas_title': 'Frame {f} / {total}  ·  Drag to select ROI  ·  Use timeline below to scrub & trim',

        # Status & dialogs
        'status_ready': 'Ready · Click "Open Video" or drag & drop a video to begin, or click "Batch Process"',
        'status_loading': 'Loading video: {name} ...',
        'status_loaded': 'Loaded {name} ({n} frames, {w}×{h}) in {dt:.2f}s — Drag on image for ROI, drag timeline to trim',
        'status_roi_back': 'Returned to ROI & Trimmer view (instant cache) — adjust ROI or trim range anytime',
        'status_roi_drag': 'Release mouse to finish ROI selection...',
        'status_roi_set': 'ROI updated: X={x}, Y={y}, W={w}, H={h} — Click "Test Parameters" to verify',
        'status_testing': 'Running parameter test...',
        'status_test_done': 'Done in {dt:.2f}s — Click "Back to ROI" to refine, or "Save Config" to export .cfg',
        'status_test_fail': 'Parameter testing failed.',
        'status_cfg_loaded': 'Loaded config: {path}',
        'status_cfg_saved': 'Saved configuration: {path}',
        'status_check_set': 'Check Frame set to frame #{f}',
        'status_exporting': 'Exporting trimmed video ({cur}/{tot} frames)...',
        'status_exported': 'Exported trimmed clip: {path} ({n} frames)',

        # Progress steps
        'prog_load': 'Loading parameters...',
        'prog_step1': 'Step 1/4: Cropping ROI & subtracting median background...',
        'prog_step2': 'Step 2/4: Detecting particles across frames...',
        'prog_step3_save': 'Step 3/4: Filtering, computing slopes & saving plots...',
        'prog_step3': 'Step 3/4: Filtering spots & computing climbing slopes...',
        'prog_step4': 'Step 4/4: Rendering diagnostic charts...',

        # Message boxes
        'msg_load_err_title': 'Video Load Error',
        'msg_load_err_body': 'Could not load video:\n{path}\n\nDetails: {err}',
        'msg_test_err_title': 'Parameter Testing Error',
        'msg_test_err_body': 'Parameter testing stopped with an error:\n\n{err}\n\nTip: Check ROI, Trim Range, Diameter, MinMass, Threshold, or Eccentricity.',
        'msg_saved_title': 'Configuration Saved',
        'msg_saved_body': 'Configuration saved to:\n{path}\n\nYou can now click "Batch Process" to process all videos in this project folder.',
        'msg_export_done_title': 'Clip Exported',
        'msg_export_done_body': 'Successfully exported {n} frames to:\n{path}',
        'msg_export_err_title': 'Export Failed',

        # File dialogs
        'dlg_open_video': 'Select Video File',
        'dlg_open_cfg': 'Select Configuration File (.cfg)',
        'dlg_open_prc': 'Select Custom Process File (.prc)',
        'dlg_select_dir': 'Select Project Folder',
        'dlg_export_mp4': 'Save Trimmed Video (.mp4)',

        # Batch dialog
        'batch_title': 'Smart Batch Process Videos (FreeClimber)',
        'batch_sec_files': '1 · Select Videos (Entire Folder or Specific Videos)',
        'batch_btn_folder': 'Select Folder...',
        'batch_btn_files': 'Select Videos...',
        'batch_chk_sub': 'Include subfolders',
        'batch_btn_all': 'All',
        'batch_btn_none': 'None',
        'batch_btn_clear': 'Clear',
        'batch_count': '{sel} / {tot} selected',
        'batch_out_hint': 'Output: Automatically creates a FreeClimber_Batch_timestamp/ subfolder with an Excel workbook (.xlsx) + a vial-check PNG for every video.',
        'batch_out_dir_set': 'New output subfolder will be created inside: {folder}',
        'batch_sec_mode': '2 · Detection, Timing Mode & Data Export',
        'batch_mode_auto': '✨ Auto-Detect Vials & Width Calibration (Recommended, no .cfg needed)',
        'batch_mode_cfg': 'Use fixed Config (.cfg):',
        'batch_vial_w_lbl': 'Vial width (cm):',
        'batch_timing_lbl': 'Velocity timing:',
        'batch_fixed_sec_lbl': 'Sec:',
        'batch_chk_coords': 'Also export per-video coordinates tables (.coordinates.xlsx & .filtered.csv in coordinates/ subfolder)',
        'batch_cfg_lbl': 'Config (.cfg):',
        'batch_browse': 'Browse...',
        'batch_sec_prog': '3 · Progress (Stop anytime — completed videos are saved incrementally)',
        'batch_status_idle': 'Click "Select Folder..." or "Select Videos..." above to build your batch queue.',
        'batch_open_out': 'Open Output Folder',
        'batch_start': '▶ Start Batch',
        'batch_stop': '⏹ Stop',
        'batch_close': 'Close',
        'batch_no_videos': 'Please check at least one video file to process.',
        'batch_no_found': 'No supported video files (.mp4 / .mov / .avi / .h264 / .mkv) were found in that folder.',
        'batch_missing_cfg': 'Please select a valid .cfg configuration file.',
        'batch_stopping': '⏹ Stop requested — saving progress and stopping safely...',
        'batch_dlg_pick_folder': 'Select Folder Containing Videos',
        'batch_dlg_pick_files': 'Select One or More Videos (Ctrl / Shift for multi-select)',
        'batch_done_title': 'Batch Processing Complete',
        'batch_done_body': 'Finished! {ok} succeeded, {fail} failed.\n\nExcel workbook & check snapshots saved to:\n{out_dir}',
        'batch_stopped_title': 'Batch Processing Stopped',
        'batch_stopped_body': 'Stopped by user (completed work preserved):\n{ok} succeeded, {fail} failed.\n\nResults & check snapshots saved to:\n{out_dir}',
    },
}


def tr(key, lang='zh', **kwargs):
    table = STRINGS.get(lang, STRINGS['zh'])
    text = table.get(key, STRINGS['en'].get(key, key))
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text

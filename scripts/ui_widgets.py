# -*- coding: utf-8 -*-
"""Modern minimalist HiDPI-aware custom wxPython widgets for FreeClimber."""

import math
import wx


class Theme:
    """Clean Nordic / Linear-inspired minimalist light palette."""
    BG = wx.Colour(244, 246, 249)            # #F4F6F9 App canvas background
    SURFACE = wx.Colour(255, 255, 255)       # #FFFFFF Card surface
    SURFACE_ALT = wx.Colour(248, 250, 252)   # #F8FAFC Subtle secondary surface
    BORDER = wx.Colour(226, 232, 240)        # #E2E8F0 Hairline border
    BORDER_STRONG = wx.Colour(203, 213, 225) # #CBD5E1

    TEXT = wx.Colour(15, 23, 42)             # #0F172A Primary slate text
    TEXT_SECONDARY = wx.Colour(71, 85, 105)  # #475569 Body label text
    TEXT_MUTED = wx.Colour(100, 116, 139)    # #64748B Muted hint text

    ACCENT = wx.Colour(37, 99, 235)          # #2563EB Primary blue
    ACCENT_HOVER = wx.Colour(29, 78, 216)    # #1D4ED8 Hover blue
    ACCENT_PRESS = wx.Colour(30, 64, 175)    # #1E40AF Active press blue
    ACCENT_SOFT = wx.Colour(239, 246, 255)   # #EFF6FF Soft blue highlight
    ACCENT_FILL = wx.Colour(191, 219, 254)   # #BFDBFE Timeline active range fill

    PLAYHEAD = wx.Colour(15, 23, 42)         # #0F172A Crisp dark playhead
    CHECK_MARK = wx.Colour(245, 158, 11)     # #F59E0B Amber check-frame marker
    TRACK_DIM = wx.Colour(226, 232, 240)     # #E2E8F0 Trimmed-out track
    DISABLED_BG = wx.Colour(226, 232, 240)
    DISABLED_FG = wx.Colour(148, 163, 184)

    @staticmethod
    def font(size=9, bold=False):
        weight = wx.FONTWEIGHT_BOLD if bold else wx.FONTWEIGHT_NORMAL
        face = 'Microsoft YaHei UI' if wx.Platform == '__WXMSW__' else ''
        return wx.Font(int(round(size)), wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, weight, False, face)


class FlatButton(wx.Panel):
    """Anti-aliased HiDPI-aware rounded flat button emitting wx.EVT_BUTTON."""

    def __init__(self, parent, label='', variant='secondary', size=wx.DefaultSize, radius=6):
        super().__init__(parent, style=wx.NO_FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._variant = variant  # 'primary', 'secondary', 'ghost', 'pill', 'accent_soft'
        self._radius_dip = radius
        self._req_size = size
        self._hover = False
        self._pressed = False
        self._enabled = True

        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetFont(Theme.font(9, bold=(variant in ('primary', 'pill', 'accent_soft'))))
        self._update_min_size()

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_up)
        self.Bind(wx.EVT_SIZE, lambda e: (self.Refresh(), e.Skip()))

    def _update_min_size(self):
        dc = wx.ClientDC(self)
        dc.SetFont(self.GetFont())
        tw, th = dc.GetTextExtent(self._label or 'A')
        pad_x = self.FromDIP(22 if self._variant == 'pill' else 24)
        pad_y = self.FromDIP(14 if self._variant == 'primary' else 10)
        req = self._req_size
        req_w = self.FromDIP(req.width) if (req != wx.DefaultSize and req.width > 0) else 0
        req_h = self.FromDIP(req.height) if (req != wx.DefaultSize and req.height > 0) else 0
        w = max(req_w, tw + pad_x, self.FromDIP(48))
        h = max(req_h, th + pad_y, self.FromDIP(30))
        self.SetMinSize(wx.Size(w, h))

    def SetLabel(self, label):
        self._label = label
        self._update_min_size()
        self.Refresh()

    def GetLabel(self):
        return self._label

    def SetVariant(self, variant):
        self._variant = variant
        self.SetFont(Theme.font(9, bold=(variant in ('primary', 'pill', 'accent_soft'))))
        self._update_min_size()
        self.Refresh()

    def Enable(self, enable=True):
        self._enabled = bool(enable)
        if not self._enabled:
            self._hover = False
            self._pressed = False
        super().Enable(self._enabled)
        self.Refresh()
        return True

    def _on_enter(self, event):
        if self._enabled:
            self._hover = True
            self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
            self.Refresh()

    def _on_leave(self, event):
        self._hover = False
        self._pressed = False
        self.SetCursor(wx.NullCursor)
        self.Refresh()

    def _on_down(self, event):
        if not self._enabled:
            return
        self._pressed = True
        self.CaptureMouse()
        self.Refresh()

    def _on_up(self, event):
        was_pressed = self._pressed
        self._pressed = False
        if self.HasCapture():
            self.ReleaseMouse()
        self.Refresh()
        if was_pressed and self._enabled:
            w, h = self.GetClientSize()
            pt = event.GetPosition()
            if 0 <= pt.x <= w and 0 <= pt.y <= h:
                evt = wx.CommandEvent(wx.wxEVT_BUTTON, self.GetId())
                evt.SetEventObject(self)
                self.GetEventHandler().ProcessEvent(evt)

    def _colors(self):
        if not self._enabled:
            return Theme.DISABLED_BG, Theme.BORDER, Theme.DISABLED_FG

        if self._variant == 'primary':
            bg = Theme.ACCENT_PRESS if self._pressed else (Theme.ACCENT_HOVER if self._hover else Theme.ACCENT)
            return bg, bg, wx.Colour(255, 255, 255)
        if self._variant == 'accent_soft':
            bg = Theme.ACCENT_FILL if self._pressed else (Theme.ACCENT_FILL if self._hover else Theme.ACCENT_SOFT)
            return bg, Theme.ACCENT, Theme.ACCENT
        if self._variant == 'pill':
            bg = Theme.ACCENT_FILL if self._pressed else (Theme.ACCENT_SOFT if self._hover else Theme.SURFACE_ALT)
            border = Theme.ACCENT if self._hover else Theme.BORDER_STRONG
            return bg, border, Theme.ACCENT
        if self._variant == 'ghost':
            bg = Theme.BORDER if self._pressed else (Theme.SURFACE_ALT if self._hover else self.GetParent().GetBackgroundColour())
            return bg, bg, Theme.TEXT_SECONDARY
        bg = Theme.BORDER if self._pressed else (Theme.SURFACE_ALT if self._hover else Theme.SURFACE)
        border = Theme.BORDER_STRONG if self._hover else Theme.BORDER
        return bg, border, Theme.TEXT

    def _on_paint(self, event):
        dc = wx.BufferedPaintDC(self)
        w, h = self.GetClientSize()
        parent_bg = self.GetParent().GetBackgroundColour()
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        bg, border, fg = self._colors()
        radius = (h / 2.0 - 1.0) if self._variant == 'pill' else float(self.FromDIP(self._radius_dip))
        radius = min(radius, h / 2.0 - 1.0)

        gc.SetBrush(wx.Brush(bg))
        gc.SetPen(wx.Pen(border, 1))
        gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), radius)

        gc.SetFont(self.GetFont(), fg)
        tw, th = gc.GetTextExtent(self._label)
        gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)


class CardPanel(wx.Panel):
    """Minimalist HiDPI-aware white card container with subtle rounded border."""

    def __init__(self, parent, title=None, pad=10):
        super().__init__(parent, style=wx.NO_FULL_REPAINT_ON_RESIZE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(Theme.SURFACE)
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, lambda e: (self.Refresh(), e.Skip()))

        p_px = self.FromDIP(pad)
        self._outer = wx.BoxSizer(wx.VERTICAL)
        self.title_ctrl = None
        if title is not None:
            self.title_ctrl = wx.StaticText(self, label='')
            self.title_ctrl.SetLabelText(title)
            self.title_ctrl.SetFont(Theme.font(9, bold=True))
            self.title_ctrl.SetForegroundColour(Theme.TEXT)
            self.title_ctrl.SetBackgroundColour(Theme.SURFACE)
            self._outer.Add(self.title_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, p_px)

            divider = wx.Panel(self, size=(-1, 1))
            divider.SetBackgroundColour(Theme.BORDER)
            self._outer.Add(divider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, self.FromDIP(7))

        self.body = wx.BoxSizer(wx.VERTICAL)
        self._outer.Add(self.body, 1, wx.EXPAND | wx.ALL, p_px)
        self.SetSizer(self._outer)

    def set_title(self, title):
        if self.title_ctrl is not None:
            self.title_ctrl.SetLabelText(title)
            self.Layout()

    def _on_paint(self, event):
        dc = wx.BufferedPaintDC(self)
        w, h = self.GetClientSize()
        parent_bg = self.GetParent().GetBackgroundColour()
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return
        gc.SetBrush(wx.Brush(Theme.SURFACE))
        gc.SetPen(wx.Pen(Theme.BORDER, 1))
        gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), float(self.FromDIP(8)))


class _SpeedChip(wx.Panel):
    """Compact HiDPI colored velocity metric card for one vial (fits 10 vials cleanly in a single row on 1080p!)."""

    def __init__(self, parent, title_text, speed_text, sub_text, dot_rgb, tooltip=''):
        super().__init__(parent, style=wx.NO_FULL_REPAINT_ON_RESIZE)
        self._dot_rgb = dot_rgb
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(Theme.SURFACE_ALT)
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, lambda e: (self.Refresh(), e.Skip()))

        d = self.FromDIP
        s = wx.BoxSizer(wx.VERTICAL)
        top = wx.BoxSizer(wx.HORIZONTAL)
        top.AddSpacer(d(11))
        lbl_t = wx.StaticText(self, label=title_text)
        lbl_t.SetFont(Theme.font(7.5, bold=True))
        lbl_t.SetForegroundColour(Theme.TEXT_SECONDARY)
        lbl_t.SetBackgroundColour(Theme.SURFACE_ALT)
        top.Add(lbl_t, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(top, 0, wx.LEFT | wx.RIGHT | wx.TOP, d(4))

        lbl_v = wx.StaticText(self, label=speed_text)
        lbl_v.SetFont(Theme.font(8.8, bold=True))
        lbl_v.SetForegroundColour(Theme.TEXT)
        lbl_v.SetBackgroundColour(Theme.SURFACE_ALT)
        s.Add(lbl_v, 0, wx.LEFT | wx.RIGHT | wx.TOP, d(4))

        lbl_s = wx.StaticText(self, label=sub_text)
        lbl_s.SetFont(Theme.font(7))
        lbl_s.SetForegroundColour(Theme.TEXT_MUTED)
        lbl_s.SetBackgroundColour(Theme.SURFACE_ALT)
        s.Add(lbl_s, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, d(4))

        if tooltip:
            for w in (self, lbl_t, lbl_v, lbl_s):
                w.SetToolTip(tooltip)

        self.SetSizer(s)
        best = self.GetBestSize()
        self.SetMinSize(wx.Size(max(best.width, d(78)), max(best.height, d(48))))

    def _on_paint(self, event):
        dc = wx.BufferedPaintDC(self)
        w, h = self.GetClientSize()
        dc.SetBackground(wx.Brush(Theme.SURFACE))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return
        d = self.FromDIP
        gc.SetBrush(wx.Brush(Theme.SURFACE_ALT))
        gc.SetPen(wx.Pen(Theme.BORDER, 1))
        gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), float(d(5)))

        r = float(d(3))
        cx = float(d(9))
        cy = float(d(10))
        gc.SetBrush(wx.Brush(wx.Colour(*self._dot_rgb)))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawEllipse(cx - r, cy - r, r * 2.0, r * 2.0)


class SpeedSummaryBar(CardPanel):
    """Results-mode header bar displaying 10+ vial climbing speeds cleanly + HD image & tracking video exports."""

    def __init__(self, parent, on_copy=None, on_export_imgs=None, on_export_vids=None, on_height_change=None):
        super().__init__(parent, pad=7)
        d = self.FromDIP
        self._n_chips = 0
        self._chip_w = d(84)
        self._chip_h = d(54)
        self._on_height_change = on_height_change

        # Row 1: Title + Mean ± SD (primary) + Pooled (secondary) | Action buttons (right)
        top_row = wx.BoxSizer(wx.HORIZONTAL)
        self.lbl_title = wx.StaticText(self, label='')
        self.lbl_title.SetFont(Theme.font(8.8, bold=True))
        self.lbl_title.SetForegroundColour(Theme.TEXT)
        self.lbl_title.SetBackgroundColour(Theme.SURFACE)

        self.lbl_mean = wx.StaticText(self, label='')
        self.lbl_mean.SetFont(Theme.font(8.5, bold=True))
        self.lbl_mean.SetForegroundColour(Theme.ACCENT)
        self.lbl_mean.SetBackgroundColour(Theme.SURFACE)

        self.lbl_overall = wx.StaticText(self, label='')
        self.lbl_overall.SetFont(Theme.font(8.0))
        self.lbl_overall.SetForegroundColour(Theme.TEXT_MUTED)
        self.lbl_overall.SetBackgroundColour(Theme.SURFACE)

        self.lbl_timing = wx.StaticText(self, label='')
        self.lbl_timing.SetFont(Theme.font(8.0, bold=True))
        self.lbl_timing.SetForegroundColour(wx.Colour(217, 119, 6))
        self.lbl_timing.SetBackgroundColour(Theme.SURFACE)

        self.btn_copy = FlatButton(self, variant='ghost', size=wx.Size(72, 26))
        self.btn_export_imgs = FlatButton(self, variant='accent_soft', size=wx.Size(112, 26))
        self.btn_export_vids = FlatButton(self, variant='primary', size=wx.Size(112, 26))

        if on_copy:
            self.btn_copy.Bind(wx.EVT_BUTTON, on_copy)
        if on_export_imgs:
            self.btn_export_imgs.Bind(wx.EVT_BUTTON, on_export_imgs)
        if on_export_vids:
            self.btn_export_vids.Bind(wx.EVT_BUTTON, on_export_vids)

        top_row.Add(self.lbl_title, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        top_row.Add(self.lbl_mean, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        top_row.Add(self.lbl_timing, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        top_row.Add(self.lbl_overall, 1, wx.ALIGN_CENTER_VERTICAL)
        top_row.Add(self.btn_copy, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(5))
        top_row.Add(self.btn_export_imgs, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(5))
        top_row.Add(self.btn_export_vids, 0, wx.ALIGN_CENTER_VERTICAL)
        self.body.Add(top_row, 0, wx.EXPAND | wx.BOTTOM, d(5))

        # Row 2: Full-width responsive wrapping (flags=0 prevents stretching last item!) + vertical scroll for 20+ vials
        self._chips_scroll = wx.ScrolledWindow(self, style=wx.VSCROLL)
        self._chips_scroll.SetBackgroundColour(Theme.SURFACE)
        self._chips_scroll.SetScrollRate(0, d(14))
        self._chips_sizer = wx.WrapSizer(wx.HORIZONTAL, flags=0)
        self._chips_scroll.SetSizer(self._chips_sizer)
        self.body.Add(self._chips_scroll, 1, wx.EXPAND)

        self.Bind(wx.EVT_SIZE, self._on_resize)

    def _recompute_scroll_height(self):
        if self._n_chips <= 0:
            self._chips_scroll.SetMinSize(wx.Size(-1, self.FromDIP(52)))
            return
        avail_w = self._chips_scroll.GetClientSize().width
        if avail_w < self.FromDIP(200):
            avail_w = max(self.GetClientSize().width - self.FromDIP(20), self.FromDIP(700))
        cols = max(1, avail_w // max(1, self._chip_w))
        rows_needed = int(math.ceil(self._n_chips / float(cols)))
        visible_rows = max(1, min(rows_needed, 2))
        target_h = visible_rows * self._chip_h + self.FromDIP(2)
        cur_min = self._chips_scroll.GetMinSize().height
        if abs(cur_min - target_h) > 2:
            self._chips_scroll.SetMinSize(wx.Size(-1, target_h))
            self._chips_scroll.FitInside()
            if self.GetParent():
                self.GetParent().Layout()
            if self._on_height_change:
                wx.CallAfter(self._on_height_change)
        else:
            self._chips_scroll.FitInside()

    def _on_resize(self, event):
        wx.CallAfter(self._recompute_scroll_height)
        event.Skip()

    def set_speeds(self, summary, tr_fn):
        self._chips_sizer.Clear(delete_windows=True)
        unit = summary['unit_zh'] if tr_fn('btn_lang') == 'EN' else summary['unit_en']
        gap = self.FromDIP(4)

        vial_items = [it for it in summary.get('items', []) if not it['is_all']]
        all_item = next((it for it in summary.get('items', []) if it['is_all']), None)

        self.lbl_title.SetLabelText(tr_fn('res_speeds_title', n=len(vial_items)))

        # Arithmetic Mean ± SD across individual vials
        slopes = [float(it['slope']) for it in vial_items if math.isfinite(float(it['slope']))]
        if len(slopes) >= 2:
            mean_v = sum(slopes) / len(slopes)
            var_v = sum((x - mean_v) ** 2 for x in slopes) / (len(slopes) - 1)
            sd_v = math.sqrt(max(0.0, var_v))
            self.lbl_mean.SetLabelText(tr_fn('res_mean_badge', m=mean_v, sd=sd_v, u=unit))
            self.lbl_mean.SetToolTip(tr_fn('tip_mean_badge'))
        elif len(slopes) == 1:
            self.lbl_mean.SetLabelText(tr_fn('res_mean_single_badge', m=slopes[0], u=unit))
            self.lbl_mean.SetToolTip(tr_fn('tip_mean_badge'))
        else:
            self.lbl_mean.SetLabelText('')

        if all_item is not None:
            self.lbl_overall.SetLabelText(
                tr_fn('res_overall_badge', v=all_item['slope'], u=unit, r=all_item['r_value'])
            )
            self.lbl_overall.SetToolTip(tr_fn('tip_overall_badge'))
        else:
            self.lbl_overall.SetLabelText('')

        # Timing mode badge (Full clip default | T50 half-to-top | Fixed N sec)
        t_mode = summary.get('timing_mode', 'per_vial')
        if t_mode == 'half_to_top':
            sec = summary.get('stop_sec')
            v_hit = summary.get('stop_trigger_vial')
            reached = summary.get('stop_reached', False)
            if reached and sec is not None and v_hit:
                self.lbl_timing.SetLabelText(tr_fn('res_timing_t50_badge', sec=sec, v=v_hit))
                self.lbl_timing.SetForegroundColour(wx.Colour(217, 119, 6))
            elif sec is not None:
                self.lbl_timing.SetLabelText(tr_fn('res_timing_t50_notop_badge', sec=sec))
                self.lbl_timing.SetForegroundColour(Theme.TEXT_SECONDARY)
            else:
                self.lbl_timing.SetLabelText('')
        elif t_mode == 'fixed_sec':
            sec = summary.get('stop_sec') or summary.get('fixed_duration_sec', 5.0)
            self.lbl_timing.SetLabelText(tr_fn('res_timing_fixed_badge', sec=sec))
            self.lbl_timing.SetForegroundColour(wx.Colour(37, 99, 235))
        else:
            self.lbl_timing.SetLabelText(tr_fn('res_timing_pervial_badge'))
            self.lbl_timing.SetForegroundColour(Theme.TEXT_SECONDARY)

        max_chip_w = self.FromDIP(78)
        max_chip_h = self.FromDIP(48)
        for item in vial_items:
            title = tr_fn('res_vial_lbl', v=item['vial_idx'])
            speed_txt = '%.2f %s' % (item['slope'], unit)
            sub_txt = 'R=%.3f' % item['r_value']
            tip = '%s  |  %.4f %s  |  R=%.4f  |  Frame %d–%d' % (
                item['vial_id'], item['slope'], unit, item['r_value'], item['first_frame'], item['last_frame']
            )
            chip = _SpeedChip(self._chips_scroll, title, speed_txt, sub_txt, item['rgb'], tooltip=tip)
            sz = chip.GetMinSize()
            max_chip_w = max(max_chip_w, sz.width)
            max_chip_h = max(max_chip_h, sz.height)
            self._chips_sizer.Add(chip, 0, wx.RIGHT | wx.BOTTOM, gap)

        self._n_chips = len(vial_items)
        self._chip_w = max_chip_w + gap
        self._chip_h = max_chip_h + gap
        self._chips_scroll.Layout()
        self._recompute_scroll_height()
        self.Layout()

    def set_busy(self, busy):
        self.btn_copy.Enable(not busy)
        self.btn_export_imgs.Enable(not busy)
        self.btn_export_vids.Enable(not busy)


class _SplashPanel(wx.Panel):
    """Child paint panel inside SplashFrame (guarantees crisp non-black rendering on Windows)."""

    def __init__(self, parent, version_str, subtitle_text, init_status):
        super().__init__(parent, style=wx.NO_FULL_REPAINT_ON_RESIZE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self._version = version_str
        self._subtitle = subtitle_text
        self._status = init_status
        self._progress = 0.08
        self._target = 0.22
        self._phase = 0.0
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def _on_paint(self, event):
        dc = wx.BufferedPaintDC(self)
        w, h = self.GetClientSize()
        dc.SetBackground(wx.Brush(Theme.SURFACE))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return
        d = self.FromDIP

        # Crisp card background & hairline border
        gc.SetBrush(wx.Brush(Theme.SURFACE))
        gc.SetPen(wx.Pen(Theme.BORDER_STRONG, 1))
        gc.DrawRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1))

        # Minimalist top blue accent bar
        gc.SetBrush(wx.Brush(Theme.ACCENT))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRectangle(0, 0, w, float(d(3)))

        # Minimalist vector logo badge on left: rounded blue square with ascending curve + 3 dots
        bx, by, bs = float(d(30)), float(d(38)), float(d(46))
        gc.SetBrush(wx.Brush(Theme.ACCENT))
        gc.DrawRoundedRectangle(bx, by, bs, bs, float(d(11)))

        gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), max(2, d(2))))
        path = gc.CreatePath()
        path.MoveToPoint(bx + bs * 0.22, by + bs * 0.74)
        path.AddCurveToPoint(
            bx + bs * 0.42, by + bs * 0.68,
            bx + bs * 0.54, by + bs * 0.40,
            bx + bs * 0.78, by + bs * 0.26,
        )
        gc.StrokePath(path)

        gc.SetBrush(wx.Brush(wx.Colour(255, 255, 255)))
        gc.SetPen(wx.TRANSPARENT_PEN)
        dot_r = float(max(2, d(3)))
        for fx, fy in ((0.26, 0.72), (0.52, 0.50), (0.76, 0.28)):
            gc.DrawEllipse(bx + bs * fx - dot_r, by + bs * fy - dot_r, dot_r * 2.0, dot_r * 2.0)

        # Brand title & version pill
        tx = float(d(92))
        gc.SetFont(Theme.font(17, bold=True), Theme.TEXT)
        title_str = 'FreeClimber'
        tw, th = gc.GetTextExtent(title_str)
        gc.DrawText(title_str, tx, float(d(36)))

        ver_str = 'v%s' % self._version
        gc.SetFont(Theme.font(8, bold=True), Theme.ACCENT)
        vw, vh = gc.GetTextExtent(ver_str)
        px = tx + tw + float(d(10))
        py = float(d(44))
        gc.SetBrush(wx.Brush(Theme.ACCENT_SOFT))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRoundedRectangle(px, py, vw + float(d(12)), vh + float(d(4)), float(d(8)))
        gc.DrawText(ver_str, px + float(d(6)), py + float(d(2)))

        # Subtitle
        gc.SetFont(Theme.font(8.5), Theme.TEXT_MUTED)
        gc.DrawText(self._subtitle, tx, float(d(68)))

        # Sleek pill progress track
        bar_x = float(d(30))
        bar_y = float(d(126))
        bar_w = float(w - d(60))
        bar_h = float(d(6))
        gc.SetBrush(wx.Brush(Theme.TRACK_DIM))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRoundedRectangle(bar_x, bar_y, bar_w, bar_h, bar_h / 2.0)

        # Filled progress bar
        fill_w = max(bar_h, bar_w * min(1.0, self._progress))
        gc.SetBrush(wx.Brush(Theme.ACCENT))
        gc.DrawRoundedRectangle(bar_x, bar_y, fill_w, bar_h, bar_h / 2.0)

        # Subtle moving sheen along filled bar
        sheen_w = min(float(d(56)), fill_w * 0.45)
        sheen_x = bar_x + self._phase * max(0.0, fill_w - sheen_w)
        gc.SetBrush(wx.Brush(wx.Colour(147, 197, 253)))
        gc.DrawRoundedRectangle(sheen_x, bar_y, sheen_w, bar_h, bar_h / 2.0)

        # Status text + percentage
        gc.SetFont(Theme.font(8.5), Theme.TEXT_SECONDARY)
        gc.DrawText(self._status, bar_x, float(d(144)))

        pct_str = '%d%%' % int(round(min(100, self._progress * 100)))
        gc.SetFont(Theme.font(8.5, bold=True), Theme.TEXT_MUTED)
        pw, _ = gc.GetTextExtent(pct_str)
        gc.DrawText(pct_str, bar_x + bar_w - pw, float(d(144)))


class SplashFrame(wx.Frame):
    """Minimalist HiDPI loading splash screen shown immediately on double-click."""

    def __init__(self, version_str, subtitle_text, init_status):
        style = wx.FRAME_NO_TASKBAR | wx.STAY_ON_TOP | wx.BORDER_NONE
        super().__init__(None, style=style)
        d = self.FromDIP
        self.SetClientSize(wx.Size(d(430), d(198)))
        self.SetBackgroundColour(Theme.SURFACE)

        self._panel = _SplashPanel(self, version_str, subtitle_text, init_status)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self._panel, 1, wx.EXPAND)
        self.SetSizer(s)
        self.Layout()

        # Apply Windows 11 native rounded corners + subtle drop shadow when available
        if wx.Platform == '__WXMSW__':
            try:
                import ctypes
                hwnd = self.GetHandle()
                pref = ctypes.c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(hwnd), 33, ctypes.byref(pref), ctypes.sizeof(pref)
                )
            except Exception:
                pass

        self._anim_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_tick, self._anim_timer)
        self._anim_timer.Start(25)

        self.Centre()

    def set_progress(self, target_frac, status_text=None):
        self._panel._target = max(self._panel._target, min(1.0, float(target_frac)))
        if status_text is not None:
            self._panel._status = status_text
        self._panel.Refresh()

    def finish_and_close(self):
        self._anim_timer.Stop()
        self.Destroy()

    def _on_tick(self, event):
        p = self._panel
        p._phase = (p._phase + 0.045) % 1.0
        if p._progress < p._target:
            p._progress += (p._target - p._progress) * 0.14
        elif p._progress < 0.94:
            p._progress += 0.0025
        p.Refresh()


class VideoTrimTimeline(wx.Panel):
    """HiDPI-aware interactive visual video timeline with draggable Start/End trim handles & live playhead."""

    def __init__(self, parent, on_scrub=None, on_range_change=None):
        super().__init__(parent, style=wx.NO_FULL_REPAINT_ON_RESIZE)
        self.SetMinSize(wx.Size(self.FromDIP(320), self.FromDIP(64)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(Theme.SURFACE)

        self._on_scrub = on_scrub
        self._on_range_change = on_range_change

        self._total = 0
        self._fps = 25.0
        self._start = 0
        self._end = 0
        self._active_stop = None  # Optional Results-mode truncation end (T50 / Fixed N sec)
        self._current = 0
        self._check_frame = 0

        self._dragging = None    # None | 'start' | 'end' | 'playhead'
        self._hover_part = None
        self._margin_x = self.FromDIP(18)

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_mouse_down)
        self.Bind(wx.EVT_MOTION, self._on_mouse_move)
        self.Bind(wx.EVT_LEFT_UP, self._on_mouse_up)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_SIZE, lambda e: (self.Refresh(), e.Skip()))

    def set_video_info(self, total_frames, fps=25.0):
        self._total = max(0, int(total_frames))
        self._fps = float(fps) if fps and float(fps) > 0 else 25.0
        self._start = 0
        self._end = self._total
        self._active_stop = None
        self._current = 0
        self._check_frame = min(int(self._fps * 2), max(0, self._total - 1))
        self.Refresh()

    def set_active_stop(self, stop_end_frame=None):
        """Visually truncate the blue analyzed bar at stop_end_frame (exclusive) in Results Mode 2/3,
        while preserving the full underlying trim range [self._start, self._end] for ROI mode."""
        if stop_end_frame is None or self._total <= 0:
            new_stop = None
        else:
            clamped = max(self._start + 1, min(int(stop_end_frame), self._end))
            new_stop = clamped if clamped < self._end else None
        if new_stop != self._active_stop:
            self._active_stop = new_stop
            if self._active_stop is not None and self._current >= self._active_stop:
                self._current = max(self._start, self._active_stop - 1)
            self.Refresh()

    def set_fps(self, fps):
        if fps and float(fps) > 0:
            self._fps = float(fps)
            self.Refresh()

    def set_range(self, start_frame, end_frame, notify=False):
        if self._total <= 0:
            return
        s = max(0, min(int(start_frame), self._total - 2))
        e = max(s + 2, min(int(end_frame), self._total))
        changed = (s != self._start or e != self._end)
        self._start, self._end = s, e
        if self._current < self._start:
            self._current = self._start
        elif self._current >= self._end:
            self._current = max(self._start, self._end - 1)
        self.Refresh()
        if notify and changed and self._on_range_change is not None:
            self._on_range_change(self._start, self._end)

    def set_current_frame(self, frame_idx, notify=False):
        if self._total <= 0:
            return
        f = max(0, min(int(frame_idx), self._total - 1))
        if f != self._current or notify:
            self._current = f
            self.Refresh()
            if notify and self._on_scrub is not None:
                self._on_scrub(self._current)

    def set_check_frame(self, frame_idx):
        if self._total <= 0:
            return
        self._check_frame = max(0, min(int(frame_idx), self._total - 1))
        self.Refresh()

    def get_range(self):
        return self._start, self._end

    def get_current_frame(self):
        return self._current

    def _track_bounds(self):
        w, h = self.GetClientSize()
        x0 = float(self._margin_x)
        x1 = float(max(self._margin_x + 20, w - self._margin_x))
        track_y = float(self.FromDIP(26))
        track_h = float(self.FromDIP(16))
        return x0, x1, track_y, track_h

    def _frame_to_x(self, frame_val):
        x0, x1, _, _ = self._track_bounds()
        if self._total <= 0:
            return x0
        frac = max(0.0, min(1.0, float(frame_val) / float(self._total)))
        return x0 + frac * (x1 - x0)

    def _x_to_frame(self, px):
        x0, x1, _, _ = self._track_bounds()
        if self._total <= 0 or x1 <= x0:
            return 0
        frac = max(0.0, min(1.0, (float(px) - x0) / (x1 - x0)))
        return int(round(frac * self._total))

    def _hit_test(self, px, py):
        if self._total <= 0:
            return None
        sx = self._frame_to_x(self._start)
        ex = self._frame_to_x(self._end)
        cx = self._frame_to_x(self._current)
        tol = self.FromDIP(11)
        y_lo, y_hi = self.FromDIP(14), self.FromDIP(52)

        if abs(px - sx) <= tol and y_lo <= py <= y_hi:
            return 'start'
        if abs(px - ex) <= tol and y_lo <= py <= y_hi:
            return 'end'
        if abs(px - cx) <= tol:
            return 'playhead'
        return 'track'

    def _on_mouse_down(self, event):
        if self._total <= 1:
            return
        pt = event.GetPosition()
        hit = self._hit_test(pt.x, pt.y)
        if hit is None:
            return
        self.CaptureMouse()
        if hit in ('start', 'end'):
            self._active_stop = None
            self._dragging = hit
        else:
            self._dragging = 'playhead'
            f = min(self._total - 1, max(0, self._x_to_frame(pt.x)))
            if self._active_stop is not None:
                f = max(self._start, min(f, self._active_stop - 1))
            self._current = f
            if self._on_scrub is not None:
                self._on_scrub(self._current)
        self.Refresh()

    def _on_mouse_move(self, event):
        if self._total <= 1:
            return
        pt = event.GetPosition()
        if self._dragging is None:
            hit = self._hit_test(pt.x, pt.y)
            if hit != self._hover_part:
                self._hover_part = hit
                if hit in ('start', 'end'):
                    self.SetCursor(wx.Cursor(wx.CURSOR_SIZEWE))
                elif hit in ('playhead', 'track'):
                    self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
                else:
                    self.SetCursor(wx.NullCursor)
                self.Refresh()
            return

        f = self._x_to_frame(pt.x)
        if self._dragging == 'start':
            new_start = max(0, min(f, self._end - 2))
            if new_start != self._start:
                self._start = new_start
                self._current = min(self._total - 1, self._start)
                if self._on_range_change is not None:
                    self._on_range_change(self._start, self._end)
                if self._on_scrub is not None:
                    self._on_scrub(self._current)
                self.Refresh()
        elif self._dragging == 'end':
            new_end = max(self._start + 2, min(f, self._total))
            if new_end != self._end:
                self._end = new_end
                self._current = min(self._total - 1, max(0, self._end - 1))
                if self._on_range_change is not None:
                    self._on_range_change(self._start, self._end)
                if self._on_scrub is not None:
                    self._on_scrub(self._current)
                self.Refresh()
        elif self._dragging == 'playhead':
            new_cur = max(0, min(f, self._total - 1))
            if self._active_stop is not None:
                new_cur = max(self._start, min(new_cur, self._active_stop - 1))
            if new_cur != self._current:
                self._current = new_cur
                if self._on_scrub is not None:
                    self._on_scrub(self._current)
                self.Refresh()

    def _on_mouse_up(self, event):
        if self._dragging is not None:
            self._dragging = None
            if self.HasCapture():
                self.ReleaseMouse()
            self.Refresh()

    def _on_leave(self, event):
        if self._dragging is None:
            self._hover_part = None
            self.SetCursor(wx.NullCursor)
            self.Refresh()

    def _on_paint(self, event):
        dc = wx.BufferedPaintDC(self)
        w, h = self.GetClientSize()
        dc.SetBackground(wx.Brush(Theme.SURFACE))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        x0, x1, ty, th = self._track_bounds()
        tw_track = max(1.0, x1 - x0)
        d = self.FromDIP

        # Base dimmed track
        gc.SetBrush(wx.Brush(Theme.TRACK_DIM))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRoundedRectangle(x0, ty, tw_track, th, float(d(4)))

        if self._total <= 0:
            gc.SetFont(Theme.font(8.5), Theme.TEXT_MUTED)
            msg = '-- / --'
            mw, mh = gc.GetTextExtent(msg)
            gc.DrawText(msg, (w - mw) / 2.0, ty + (th - mh) / 2.0)
            return

        sx = self._frame_to_x(self._start)
        ex = self._frame_to_x(self._end)
        vis_end = self._active_stop if (self._active_stop is not None and self._active_stop < self._end) else self._end
        vex = self._frame_to_x(vis_end)
        cx = self._frame_to_x(self._current)
        kx = self._frame_to_x(self._check_frame)

        # If truncated by Mode 2 (T50) / Mode 3 (Fixed N sec), show full original clip lightly in muted gray
        # so the bright blue bar strictly represents the actual analyzed 5-6s window!
        if self._active_stop is not None and self._active_stop < self._end:
            tail_w = max(1.0, ex - vex)
            gc.SetBrush(wx.Brush(wx.Colour(226, 232, 240)))
            gc.SetPen(wx.Pen(wx.Colour(148, 163, 184), 1, wx.PENSTYLE_SHORT_DASH))
            gc.DrawRoundedRectangle(vex, ty, tail_w, th, float(d(3)))

        # Active kept / analyzed clip region (blue bar)
        active_w = max(2.0, vex - sx)
        gc.SetBrush(wx.Brush(Theme.ACCENT_FILL))
        gc.SetPen(wx.Pen(Theme.ACCENT, max(1, d(2))))
        gc.DrawRoundedRectangle(sx, ty, active_w, th, float(d(3)))

        # Crisp stop-frame boundary line when truncated in Results mode
        if self._active_stop is not None and self._active_stop < self._end:
            gc.SetPen(wx.Pen(wx.Colour(239, 68, 68), max(2, d(2))))
            gc.StrokeLine(vex, ty - float(d(5)), vex, ty + th + float(d(5)))

        # Check-frame amber diamond marker
        gc.SetBrush(wx.Brush(Theme.CHECK_MARK))
        gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), 1))
        path = gc.CreatePath()
        cy_m = ty + th + 1.0
        dr = float(d(5))
        path.MoveToPoint(kx, cy_m - dr)
        path.AddLineToPoint(kx + dr, cy_m)
        path.AddLineToPoint(kx, cy_m + dr)
        path.AddLineToPoint(kx - dr, cy_m)
        path.CloseSubpath()
        gc.DrawPath(path)

        # Left & Right trim handles (mute right handle when Results Mode 2/3 truncates earlier at vex)
        is_trunc = (self._active_stop is not None and self._active_stop < self._end)
        handle_w = float(d(10))
        handle_h = th + float(d(8))
        handle_y = ty - float(d(4))
        for part, hx in (('start', sx), ('end', ex)):
            is_hot = (self._dragging == part or self._hover_part == part)
            if part == 'end' and is_trunc and not is_hot:
                fill = wx.Colour(148, 163, 184)
            else:
                fill = Theme.ACCENT_HOVER if is_hot else Theme.ACCENT
            gc.SetBrush(wx.Brush(fill))
            gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), max(1, d(2))))
            gc.DrawRoundedRectangle(hx - handle_w / 2.0, handle_y, handle_w, handle_h, float(d(4)))
            gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), 1))
            gc.StrokeLine(hx, handle_y + float(d(6)), hx, handle_y + handle_h - float(d(6)))

        # Playhead needle + top knob
        gc.SetPen(wx.Pen(Theme.PLAYHEAD, max(1, d(2))))
        gc.StrokeLine(cx, float(d(12)), cx, ty + th + float(d(4)))
        gc.SetBrush(wx.Brush(Theme.PLAYHEAD))
        gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), max(1, d(2))))
        kr = float(d(5))
        gc.DrawEllipse(cx - kr, float(d(6)), kr * 2.0, kr * 2.0)

        # Floating frame pill badge while dragging
        if self._dragging is not None:
            if self._dragging == 'start':
                bx, label = sx, str(self._start)
            elif self._dragging == 'end':
                bx, label = ex, str(self._end)
            else:
                bx, label = cx, str(self._current)
            gc.SetFont(Theme.font(8, bold=True), wx.Colour(255, 255, 255))
            lw, lh = gc.GetTextExtent(label)
            pw, ph = lw + float(d(10)), lh + float(d(4))
            px = max(2.0, min(w - pw - 2.0, bx - pw / 2.0))
            gc.SetBrush(wx.Brush(Theme.TEXT))
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.DrawRoundedRectangle(px, 1.0, pw, ph, float(d(4)))
            gc.DrawText(label, px + float(d(5)), float(d(2)))

        # Ruler ticks & timestamps underneath
        gc.SetFont(Theme.font(7.5), Theme.TEXT_MUTED)
        gc.SetPen(wx.Pen(Theme.BORDER_STRONG, 1))
        n_ticks = min(8, max(2, int(tw_track // float(d(100)))))
        for i in range(n_ticks + 1):
            frac = i / float(n_ticks)
            tx = x0 + frac * tw_track
            f_num = int(round(frac * self._total))
            t_sec = f_num / self._fps
            gc.StrokeLine(tx, ty + th + float(d(4)), tx, ty + th + float(d(7)))
            lbl = '%d (%.1fs)' % (f_num, t_sec)
            lw, _ = gc.GetTextExtent(lbl)
            lx = tx if i == 0 else (tx - lw if i == n_ticks else tx - lw / 2.0)
            gc.DrawText(lbl, lx, ty + th + float(d(8)))
